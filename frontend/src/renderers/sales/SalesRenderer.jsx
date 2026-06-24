import Field from "../../components/common/Field";
import ResultCard from "../../components/common/ResultCard";
import "./SalesRenderer.css";

const numberFormatter = new Intl.NumberFormat("ko-KR");

function formatMoney(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) return value || "-";
  return `${numberFormatter.format(number)}원`;
}

function formatDate(value) {
  if (!value) return "-";
  return String(value).slice(0, 10);
}

function Metric({ label, value, money = false }) {
  return (
    <div className="salesMetric">
      <div className="salesMetricLabel">{label}</div>
      <div className="salesMetricValue">{money ? formatMoney(value) : value ?? 0}</div>
    </div>
  );
}

function CountList({ title, values }) {
  const entries = Object.entries(values ?? {});
  if (entries.length === 0) return null;

  return (
    <section className="salesSection">
      <div className="salesSectionTitle">{title}</div>
      <div className="salesChips">
        {entries.map(([label, count]) => (
          <span className="salesChip" key={label}>
            {label} <strong>{numberFormatter.format(Number(count) || 0)}</strong>
          </span>
        ))}
      </div>
    </section>
  );
}

function ProjectCard({ project }) {
  const highlightFields = new Set(project.highlight_fields ?? []);

  return (
    <div className="dataItem salesProjectItem">
      <div className="salesProjectHeader">
        <div>
          <div className="itemTitle">{project.project_name || "사업명 미정"}</div>
          <div className="itemSubtitle">
            {project.customer_name || "고객명 미정"}
            {project.project_id ? ` · ID ${project.project_id}` : ""}
          </div>
        </div>
        {project.sales_stage && (
          <span className="salesStage">{project.sales_stage}</span>
        )}
      </div>

      <div className="salesProjectGrid">
        <Field label="담당자" highlight={highlightFields.has("owner_name")}>
          {project.owner_name}
        </Field>
        <Field label="계약 상태" highlight={highlightFields.has("contract_status")}>
          {project.contract_status}
        </Field>
        <Field label="계약 예정" highlight={highlightFields.has("contract_due_date")}>
          {formatDate(project.contract_due_date)}
        </Field>
        <Field label="납품 예정" highlight={highlightFields.has("delivery_due_date")}>
          {formatDate(project.delivery_due_date)}
        </Field>
        <Field label="수금 예정" highlight={highlightFields.has("payment_due_date")}>
          {formatDate(project.payment_due_date)}
        </Field>
        <Field label="입찰 마감" highlight={highlightFields.has("bid_due_date")}>
          {project.bid_due_date ? formatDate(project.bid_due_date) : "미등록"}
        </Field>
        <Field label="제안서 제출" highlight={highlightFields.has("proposal_due_date")}>
          {project.proposal_due_date
            ? formatDate(project.proposal_due_date)
            : "미등록"}
        </Field>
        <Field label="프로젝트 종료" highlight={highlightFields.has("project_end_date")}>
          {project.project_end_date
            ? formatDate(project.project_end_date)
            : "미등록"}
        </Field>
        <Field label="수금 상태" highlight={highlightFields.has("payment_status")}>
          {project.payment_status}
        </Field>
        <Field label="예상 매출" highlight={highlightFields.has("expected_amount")}>
          {project.expected_amount != null ? formatMoney(project.expected_amount) : null}
        </Field>
        <Field label="미수금" highlight={highlightFields.has("unpaid_amount")}>
          {project.unpaid_amount != null ? formatMoney(project.unpaid_amount) : null}
        </Field>
      </div>

      <Field label="다음 업무">{project.next_action}</Field>
    </div>
  );
}

export function SalesSummaryRenderer({ payload }) {
  const data = payload?.data ?? {};
  const owners = data.owners ?? [];

  if (owners.length > 0) {
    return (
      <ResultCard
        badge="영업 분석"
        title={payload?.title || "담당자별 실적"}
        message={payload?.message}
      >
        <div className="salesMetrics salesMetricsCompact">
          <Metric label="담당자 수" value={data.total_owners ?? owners.length} />
        </div>
        <div className="genericList">
          {owners.map((owner, index) => (
            <div className="dataItem" key={owner.owner_name ?? index}>
              <div className="itemTitle">{owner.owner_name || "담당자 미정"}</div>
              <div className="salesOwnerMetrics">
                <Metric label="사업" value={owner.project_count} />
                <Metric label="예상 매출" value={owner.expected_amount} money />
                <Metric label="예상 이익" value={owner.expected_profit} money />
                <Metric label="미수금" value={owner.unpaid_amount} money />
              </div>
            </div>
          ))}
        </div>
      </ResultCard>
    );
  }

  return (
    <ResultCard
      badge="영업 분석"
      title={payload?.title || "영업 현황 요약"}
      message={payload?.message}
    >
      <div className="salesMetrics">
        <Metric label="전체 사업" value={data.total_projects} />
        <Metric label="예상 매출" value={data.total_expected_amount} money />
        <Metric label="예상 이익" value={data.total_expected_profit} money />
        <Metric label="미수금" value={data.total_unpaid_amount} money />
      </div>
      <div className="salesMetrics salesMetricsCompact">
        <Metric label="계약 예정" value={data.contract_due_count} />
        <Metric label="납품 예정" value={data.delivery_due_count} />
        <Metric label="수금 예정" value={data.payment_due_count} />
        <Metric label="수금 연체" value={data.overdue_payment_count} />
      </div>
      <CountList title="사업 단계" values={data.stage_counts} />
      <CountList title="계약 상태" values={data.contract_status_counts} />
      <CountList title="수금 상태" values={data.payment_status_counts} />
    </ResultCard>
  );
}

export function SalesPipelineRenderer({ payload }) {
  const data = payload?.data ?? {};
  const stages = data.stages ?? [];

  return (
    <ResultCard
      badge="영업 대시보드"
      title={payload?.title || "사업 단계 현황"}
      message={payload?.message}
    >
      <div className="salesMetrics salesMetricsCompact">
        <Metric label="전체 사업" value={data.total_projects} />
      </div>
      {stages.length === 0 ? (
        <div className="empty">표시할 사업 단계가 없습니다.</div>
      ) : (
        <div className="genericList">
          {stages.map((stage) => (
            <div className="dataItem salesPipelineItem" key={stage.sales_stage}>
              <div>
                <div className="itemTitle">{stage.sales_stage || "단계 미정"}</div>
                <div className="itemSubtitle">{stage.count ?? 0}건</div>
              </div>
              <strong>{formatMoney(stage.expected_amount)}</strong>
            </div>
          ))}
        </div>
      )}
    </ResultCard>
  );
}

export function SalesProjectListRenderer({ payload }) {
  const data = payload?.data ?? {};
  const projects = data.projects ?? [];

  return (
    <ResultCard
      badge="영업 사업 목록"
      title={payload?.title || "사업 조회 결과"}
      message={payload?.message}
    >
      <div className="salesResultCount">총 {data.count ?? projects.length}건</div>
      {data.total_unpaid_amount != null && (
        <div className="salesCallout">
          미수금 합계 <strong>{formatMoney(data.total_unpaid_amount)}</strong>
        </div>
      )}
      {projects.length === 0 ? (
        <div className="empty">조건에 해당하는 사업이 없습니다.</div>
      ) : (
        <div className="genericList">
          {projects.map((project, index) => (
            <ProjectCard project={project} key={project.project_id ?? index} />
          ))}
        </div>
      )}
    </ResultCard>
  );
}

export function SalesProjectDetailRenderer({ payload }) {
  const data = payload?.data ?? {};
  const project = data.project;

  return (
    <ResultCard
      badge="영업 사업 상세"
      title={payload?.title || "사업 상세 정보"}
      message={payload?.message}
    >
      {!data.found || !project ? (
        <div className="empty">사업 정보를 찾지 못했습니다.</div>
      ) : (
        <ProjectCard project={project} />
      )}
    </ResultCard>
  );
}

export function SalesRecommendationsRenderer({ payload }) {
  const data = payload?.data ?? {};
  const recommendations = data.recommendations ?? [];

  return (
    <ResultCard
      badge="영업 추천"
      title={payload?.title || "영업 추천 업무"}
      message={payload?.message}
    >
      <div className="salesResultCount">총 {data.count ?? recommendations.length}건</div>
      {recommendations.length === 0 ? (
        <div className="empty">현재 추천할 업무가 없습니다.</div>
      ) : (
        <div className="genericList">
          {recommendations.map((item, index) => (
            <div
              className={`dataItem salesRecommendation salesPriority-${item.priority || "normal"}`}
              key={item.id ?? index}
            >
              <div className="salesProjectHeader">
                <div>
                  <div className="itemTitle">{item.project_name || "사업명 미정"}</div>
                  <div className="itemSubtitle">
                    {item.owner_name || "담당자 미정"}
                    {item.project_id ? ` · ID ${item.project_id}` : ""}
                  </div>
                </div>
                <span className="salesPriority">{item.priority || "normal"}</span>
              </div>
              <Field label="예정일">{formatDate(item.due_date)}</Field>
              <Field label="추천 이유">{item.reason}</Field>
              <Field label="추천 업무">{item.suggested_action}</Field>
            </div>
          ))}
        </div>
      )}
    </ResultCard>
  );
}
