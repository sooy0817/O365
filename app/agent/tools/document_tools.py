from langchain.tools import tool

from app.agent.o365_response import build_tool_response
from app.document.document_service import DocumentService


def create_document_tools(access_token: str) -> dict[str, object]:
    service = DocumentService(access_token)

    @tool
    def search_documents(query: str, top: int = 10) -> str:
        """OneDrive와 SharePoint에서 문서 파일을 검색한다."""
        documents = service.search_documents(query=query, top=top)
        return build_tool_response(
            type_="document_search",
            title="문서 검색 결과",
            data={"query": query, "documents": documents},
        )

    @tool
    def get_document_text(
        drive_id: str,
        item_id: str,
        file_name: str = "",
        max_chars: int = 20000,
    ) -> str:
        """검색 결과의 실제 drive_id와 item_id로 문서 본문을 읽는다."""
        document = service.get_document_text(
            drive_id=drive_id,
            item_id=item_id,
            file_name=file_name,
            max_chars=max_chars,
        )
        return build_tool_response(
            type_="document_content",
            title=file_name or "문서 본문",
            data={"document": document},
        )

    return {
        "search_documents": search_documents,
        "get_document_text": get_document_text,
    }


def get_document_tools(access_token: str) -> list[object]:
    tools = create_document_tools(access_token)
    return [tools["search_documents"], tools["get_document_text"]]
