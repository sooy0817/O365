import ResultCard from "../components/common/ResultCard";

export default function AuthRequiredRenderer({ payload }) {
  const loginUrl = payload?.data?.login_url;
  const message =
    payload?.message || "Microsoft 365 계정 연결이 필요합니다.";

  return (
    <ResultCard badge="로그인 필요" title="Microsoft 365 로그인">
      <div className="structuredMessage">{message}</div>

      {loginUrl && (
        <div className="authActionRow">
          <a
            href={loginUrl}
            target="_blank"
            rel="noreferrer"
            className="actionButton"
          >
            Microsoft 365 로그인
          </a>
        </div>
      )}
    </ResultCard>
  );
}
