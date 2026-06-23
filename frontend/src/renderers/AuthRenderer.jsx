import ResultCard from "../components/common/ResultCard";

export default function AuthRequiredRenderer({ payload }) {
  const loginUrl = payload?.data?.login_url;
  const message = payload?.message || "로그인이 필요합니다.";

  return (
    <ResultCard badge="로그인 필요" title="🔐 Microsoft 365 로그인">
      <div className="structuredMessage">{message}</div>

      {loginUrl && (
        <div style={{ marginTop: "16px" }}>
          <a
            href={loginUrl}
            target="_blank"
            rel="noreferrer"
            className="openLink"
            style={{
              display: "inline-block",
              padding: "12px 24px",
              backgroundColor: "#0078d4",
              color: "white",
              textDecoration: "none",
              borderRadius: "4px",
              fontWeight: "500",
            }}
          >
            Microsoft 365 로그인
          </a>
        </div>
      )}
    </ResultCard>
  );
}

