# O365 Agent

Microsoft Graph API를 사용한 Office 365 자동화 에이전트

## 설치

```bash
py -3.12 -m venv .venv
py -m pip --python .venv install -r requirements.lock.txt
```

`requirements.txt`는 직접 의존성, `requirements.lock.txt`는 전체 고정 버전이다.

## 설정

`.env` 파일에 CLIENT_ID 설정:

```
CLIENT_ID=your_client_id_here
```

## 구조

- `app/core/` - 인증, 설정, 예외 처리
- `app/graph/` - Graph API 클라이언트 및 응답 처리
- `app/calendar/` - 캘린더 서비스, 스키마, 라우터
- `app/todo/` - 할일 서비스, 스키마, 라우터
- `app/mail/` - 메일 서비스, 스키마, 라우터
- `app/assistant/` - 인텐트 인식 및 명령 처리
- `app/mcp/` - MCP 서버 및 도구 정의
- `scripts/` - 테스트 스크립트

## 실행

```bash
.venv/Scripts/python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

## 검증

```bash
.venv/Scripts/python -m unittest discover -s tests -v
.venv/Scripts/python -m scripts.trace_router_fixtures
.venv/Scripts/python -m scripts.trace_calendar_smoke
```

Langfuse 설정과 Dataset 승격 기준은 `docs/refactoring/langfuse-validation.md`를 참고한다.
