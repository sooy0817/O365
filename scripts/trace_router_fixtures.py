import argparse
import asyncio
import json
from pathlib import Path

from dotenv import load_dotenv

from app.agent.confirmation.resolver import ConfirmationResolver
from app.agent.contracts import (
    AgentDomain,
    ConfirmationDecision,
    PendingAction,
    RouteSource,
)
from app.agent.routing.router import O365Router
from app.observability.langfuse_tracing import flush_langfuse, trace_request


ROOT = Path(__file__).parents[1]
FIXTURE_PATH = ROOT / "tests" / "fixtures" / "routing_cases.json"


async def run_fixtures(limit: int | None = None) -> int:
    cases = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    if limit is not None:
        cases = cases[:limit]

    router = O365Router()
    confirmation_resolver = ConfirmationResolver()
    passed = 0

    for case in cases:
        context = case.get("context", {})
        active_value = context.get("active_domain")
        active_domain = AgentDomain(active_value) if active_value else None

        with trace_request(
            name="router-fixture",
            user_id="router-fixture-runner",
            session_id="router-fixtures",
            input_data={"case_id": case["id"], "message": case["message"]},
            metadata={"expected_domain": case["expected_domain"]},
            tags=["evaluation", "router-fixture"],
        ) as trace:
            pending_data = context.get("pending_action")
            confirmation_decision = None
            if pending_data:
                pending_action = PendingAction.model_validate(pending_data)
                resolution = await confirmation_resolver.resolve(
                    user_message=case["message"],
                    pending_action=pending_action,
                )
                confirmation_decision = resolution.decision.value
                if resolution.decision in {
                    ConfirmationDecision.APPROVE,
                    ConfirmationDecision.REJECT,
                }:
                    actual_domain = pending_action.domain
                    actual_source = RouteSource.PENDING_ACTION
                else:
                    decision = await router.route(
                        user_message=case["message"],
                        active_domain=active_domain,
                    )
                    actual_domain = decision.domain
                    actual_source = decision.source
            else:
                decision = await router.route(
                    user_message=case["message"],
                    active_domain=active_domain,
                )
                actual_domain = decision.domain
                actual_source = decision.source

            expected_source = case.get("expected_source")
            is_passed = actual_domain.value == case["expected_domain"] and (
                expected_source is None or actual_source.value == expected_source
            )
            passed += int(is_passed)
            trace.update(
                output={
                    "actual_domain": actual_domain.value,
                    "expected_domain": case["expected_domain"],
                    "actual_source": actual_source.value,
                    "expected_source": expected_source,
                    "confirmation_decision": confirmation_decision,
                    "passed": is_passed,
                },
                metadata={
                    "case_id": case["id"],
                },
                level="DEFAULT" if is_passed else "WARNING",
            )

        status = "PASS" if is_passed else "FAIL"
        print(
            f"[{status}] {case['id']}: "
            f"expected={case['expected_domain']}/{expected_source or '*'} "
            f"actual={actual_domain.value}/{actual_source.value}"
        )

    flush_langfuse()
    print(f"Router fixtures: {passed}/{len(cases)} passed")
    return 0 if passed == len(cases) else 1


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()
    load_dotenv(ROOT / ".env")
    return asyncio.run(run_fixtures(limit=args.limit))


if __name__ == "__main__":
    raise SystemExit(main())
