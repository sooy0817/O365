import { useEffect, useState } from "react";

const STEPS = [
  "영업 데이터를 조회하고 있습니다",
  "조건에 맞는 항목을 계산하고 있습니다",
  "답변을 정리하고 있습니다",
];

export default function LoadingMessage() {
  const [stepIndex, setStepIndex] = useState(0);

  useEffect(() => {
    const timer = window.setInterval(() => {
      setStepIndex((current) => (current + 1) % STEPS.length);
    }, 1400);

    return () => window.clearInterval(timer);
  }, []);

  return (
    <div className="loadingMessage" aria-live="polite">
      <div className="loadingMessageMain">
        <span className="loadingSpinner" aria-hidden="true">
          <span />
          <span />
          <span />
        </span>
        <span className="loadingStep">{STEPS[stepIndex]}...</span>
      </div>
      <div className="loadingHint">잠시만 기다려 주세요.</div>
    </div>
  );
}
