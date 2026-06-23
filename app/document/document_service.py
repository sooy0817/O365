import io
import re
import zipfile
from html import unescape
from xml.etree import ElementTree

import requests


GRAPH_BASE_URL = "https://graph.microsoft.com/v1.0"


class DocumentService:
    def __init__(self, access_token: str):
        self.access_token = access_token

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
        }

    def search_documents(self, query: str, top: int = 10) -> list[dict]:
        query = query.strip()
        if not query:
            raise ValueError("query is required")
        top = max(1, min(int(top), 25))
        response = requests.post(
            f"{GRAPH_BASE_URL}/search/query",
            headers=self._headers(),
            json={
                "requests": [
                    {
                        "entityTypes": ["driveItem"],
                        "query": {"queryString": query},
                        "from": 0,
                        "size": top,
                        "fields": [
                            "id",
                            "name",
                            "webUrl",
                            "size",
                            "lastModifiedDateTime",
                            "file",
                            "parentReference",
                        ],
                    }
                ]
            },
            timeout=30,
        )
        self._raise_for_graph_error(response)
        body = response.json()
        results: list[dict] = []
        for search_response in body.get("value", []):
            for container in search_response.get("hitsContainers", []):
                for hit in container.get("hits", []):
                    resource = hit.get("resource") or {}
                    parent = resource.get("parentReference") or {}
                    results.append(
                        {
                            "id": resource.get("id"),
                            "drive_id": parent.get("driveId"),
                            "name": resource.get("name"),
                            "web_url": resource.get("webUrl"),
                            "size": resource.get("size"),
                            "last_modified": resource.get("lastModifiedDateTime"),
                            "mime_type": (resource.get("file") or {}).get("mimeType"),
                            "summary": hit.get("summary"),
                        }
                    )
        return results

    def get_document_text(
        self,
        drive_id: str,
        item_id: str,
        file_name: str = "",
        max_chars: int = 20000,
    ) -> dict:
        if not drive_id or not item_id:
            raise ValueError("drive_id and item_id are required")
        max_chars = max(1000, min(int(max_chars), 30000))
        response = requests.get(
            f"{GRAPH_BASE_URL}/drives/{drive_id}/items/{item_id}/content",
            headers={"Authorization": f"Bearer {self.access_token}"},
            timeout=30,
        )
        self._raise_for_graph_error(response)
        content_type = response.headers.get("Content-Type", "").split(";", 1)[0]
        text = self._extract_text(response.content, file_name, content_type)
        truncated = len(text) > max_chars
        return {
            "drive_id": drive_id,
            "item_id": item_id,
            "name": file_name,
            "content_type": content_type,
            "text": text[:max_chars],
            "truncated": truncated,
        }

    @staticmethod
    def _extract_text(content: bytes, file_name: str, content_type: str) -> str:
        lowered = file_name.lower()
        if lowered.endswith(".docx") or "wordprocessingml" in content_type:
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                xml = archive.read("word/document.xml")
            root = ElementTree.fromstring(xml)
            paragraphs = []
            for paragraph in root.iter(
                "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p"
            ):
                words = [node.text or "" for node in paragraph.iter() if node.tag.endswith("}t")]
                if words:
                    paragraphs.append("".join(words))
            return "\n".join(paragraphs)

        if content_type == "application/pdf" or lowered.endswith(".pdf"):
            raise ValueError("PDF 본문 분석은 아직 지원하지 않습니다.")

        text = content.decode("utf-8", errors="replace")
        if content_type == "text/html" or lowered.endswith((".html", ".htm")):
            text = re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>", " ", text, flags=re.I)
            text = re.sub(r"<[^>]+>", " ", text)
            text = unescape(text)
        return re.sub(r"\r\n?", "\n", text).strip()

    @staticmethod
    def _raise_for_graph_error(response: requests.Response) -> None:
        if response.status_code >= 400:
            raise RuntimeError(f"Graph API error: HTTP {response.status_code}")
