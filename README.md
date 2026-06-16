# O365 Agent

Microsoft Graph API를 사용한 Office 365 자동화 에이전트

## 설치

```bash
python -m venv .venv
source .venv/Scripts/activate  # Windows Git Bash
pip install -r requirements.txt
```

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
python -m app.main
```
