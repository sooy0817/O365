import Field from "../../components/common/Field";
import OpenLink from "../../components/common/OpenLink";
import ResultCard from "../../components/common/ResultCard";
import { formatListValue } from "../../utils/formatters";

const HIDDEN_LIST_FIELDS = [
  "id",
  "ContentType",
  "LinkTitle",
  "LinkTitleNoMenu",
  "AuthorLookupId",
  "EditorLookupId",
  "ItemChildCount",
  "FolderChildCount",
];

export function TeamsListRenderer({ payload }) {
  const teams = payload?.data?.teams ?? [];
  const title = payload?.title || "Teams 목록";

  return (
    <ResultCard badge="Teams" title={title}>
      {teams.length === 0 ? (
        <div className="empty">참여 중인 팀이 없어요.</div>
      ) : (
        <div className="genericList">
          {teams.map((team, index) => (
            <div className="dataItem" key={team.id ?? index}>
              <div className="itemTitle">
                {team.display_name || team.displayName || "팀 이름 없음"}
              </div>
              <Field label="설명">{team.description}</Field>
            </div>
          ))}
        </div>
      )}
    </ResultCard>
  );
}

export function TeamListsRenderer({ payload }) {
  const lists = payload?.data?.lists ?? [];
  const teamName = payload?.data?.team_name;
  const title = payload?.title || "Lists 목록";

  return (
    <ResultCard badge="Lists" title={title}>
      {teamName && <div className="structuredMessage">팀: {teamName}</div>}

      {lists.length === 0 ? (
        <div className="empty">목록이 없어요.</div>
      ) : (
        <div className="genericList">
          {lists.map((list, index) => (
            <div className="dataItem" key={list.id ?? index}>
              <div className="itemTitle">
                {list.display_name ||
                  list.displayName ||
                  list.name ||
                  "목록 이름 없음"}
              </div>
              <OpenLink href={list.web_url || list.webUrl}>
                SharePoint에서 보기
              </OpenLink>
            </div>
          ))}
        </div>
      )}
    </ResultCard>
  );
}

export function SiteListsRenderer({ payload }) {
  const lists = payload?.data?.lists ?? [];
  const siteName = payload?.data?.site_name || payload?.data?.site_path;
  const title = payload?.title || "사이트 목록";

  return (
    <ResultCard badge="Lists" title={title}>
      {siteName && <div className="structuredMessage">사이트: {siteName}</div>}

      {lists.length === 0 ? (
        <div className="empty">이 사이트에 목록이 없어요.</div>
      ) : (
        <div className="genericList">
          {lists.map((list, index) => {
            const name =
              list.display_name || list.displayName || list.name || "목록 이름 없음";
            const url = list.web_url || list.webUrl;

            return (
              <div className="dataItem" key={list.id ?? index}>
                <div className="itemTitle">
                  {index + 1}. {name}
                </div>
                <Field label="내부 이름">{list.name}</Field>
                <Field label="링크">
                  <OpenLink href={url}>SharePoint에서 보기</OpenLink>
                </Field>
              </div>
            );
          })}
        </div>
      )}
    </ResultCard>
  );
}

export function ListItemsRenderer({ payload }) {
  const items = payload?.data?.items ?? [];
  const listName = payload?.data?.list_name;
  const teamName = payload?.data?.team_name;
  const title = payload?.title || "목록 항목";

  return (
    <ResultCard badge="목록 항목" title={title}>
      {teamName && listName && (
        <div className="structuredMessage">
          {teamName} / {listName}
        </div>
      )}

      {items.length === 0 ? (
        <div className="empty">항목이 없어요.</div>
      ) : (
        <div className="genericList">
          {items.map((item, index) => {
            const fields = item.fields || {};
            const displayTitle =
              fields.Title ||
              fields.LinkTitle ||
              item.name ||
              `항목 #${item.id || index + 1}`;
            const fieldEntries = Object.entries(fields).filter(([key, value]) => {
              if (key.startsWith("@") || key.startsWith("_")) return false;
              if (HIDDEN_LIST_FIELDS.includes(key)) return false;
              if (value === null || value === undefined || value === "") return false;
              return true;
            });

            return (
              <div className="dataItem" key={item.id ?? index}>
                <div className="itemTitle">{displayTitle}</div>
                <Field label="작성일">
                  {formatListValue("Created", fields.Created)}
                </Field>
                <Field label="수정일">
                  {formatListValue("Modified", fields.Modified)}
                </Field>
                <Field label="첨부파일">
                  {formatListValue("Attachments", fields.Attachments)}
                </Field>
                {fieldEntries
                  .filter(
                    ([key]) =>
                      !["Title", "Created", "Modified", "Attachments"].includes(
                        key
                      )
                  )
                  .map(([key, value]) => (
                    <Field key={key} label={key}>
                      {formatListValue(key, value)}
                    </Field>
                  ))}
              </div>
            );
          })}
        </div>
      )}
    </ResultCard>
  );
}

