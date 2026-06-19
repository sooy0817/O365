"""
서버 로그 테스트용 간단한 스크립트
uvicorn을 직접 실행해서 로그를 확인
"""
import uvicorn
import sys

if __name__ == "__main__":
    print("=" * 60)
    print("서버 시작 중...")
    print("로그가 여기에 출력됩니다")
    print("=" * 60)
    
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        log_level="debug"
    )
