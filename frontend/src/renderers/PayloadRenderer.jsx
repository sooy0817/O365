import AuthRequiredRenderer from "./AuthRenderer";
import GenericRenderer from "./GenericRenderer";
import ClarificationRenderer from "./clarification/ClarificationRenderer";
import {
  CalendarConfirmRenderer,
  CalendarConflictRenderer,
  CalendarCreatedRenderer,
  CalendarListRenderer,
} from "./calendar/CalendarRenderer";
import {
  ListItemsRenderer,
  SiteListsRenderer,
  TeamListsRenderer,
  TeamsListRenderer,
} from "./lists/ListsRenderer";
import {
  NotificationCreatedRenderer,
  NotificationDisabledRenderer,
  NotificationListRenderer,
} from "./notification/NotificationRenderer";
import {
  TodoCompletedRenderer,
  TodoCreatedRenderer,
  TodoDeletedRenderer,
  TodoListRenderer,
  TodoListsRenderer,
} from "./todo/TodoRenderer";
import {
  SalesPipelineRenderer,
  SalesAmountSummaryRenderer,
  SalesCollectionListRenderer,
  SalesGroupSummaryRenderer,
  SalesProjectDetailRenderer,
  SalesProjectListRenderer,
  SalesRankingRenderer,
  SalesRecommendationsRenderer,
  SalesSummaryRenderer,
} from "./sales/SalesRenderer";

export default function PayloadRenderer({ response, onSelectClarification }) {
  if (!response) return <div className="content">응답이 비어 있어요.</div>;

  if (typeof response === "string") {
    return <div className="content">{response}</div>;
  }

  if (typeof response !== "object") {
    return <div className="content">{String(response)}</div>;
  }

  const type = String(response.type ?? "").trim().toUpperCase();

  switch (type) {
    case "TEXT":
      return (
        <div className="content">
          {response.message || response.title || "처리했습니다."}
        </div>
      );
    case "AUTH_REQUIRED":
      return <AuthRequiredRenderer payload={response} />;
    case "CLARIFICATION_REQUIRED":
      return (
        <ClarificationRenderer
          payload={response}
          onSelect={onSelectClarification}
        />
      );
    case "CALENDAR_LIST":
      return <CalendarListRenderer payload={response} />;
    case "CALENDAR_EVENT_CREATED":
      return <CalendarCreatedRenderer payload={response} />;
    case "CALENDAR_CONFLICT":
      return <CalendarConflictRenderer payload={response} />;
    case "CALENDAR_CREATE_CONFIRM_REQUIRED":
      return <CalendarConfirmRenderer payload={response} />;
    case "TODO_LISTS":
      return <TodoListsRenderer payload={response} />;
    case "TODO_LIST":
      return <TodoListRenderer payload={response} />;
    case "TODO_CREATED":
      return <TodoCreatedRenderer payload={response} />;
    case "TODO_COMPLETED":
      return <TodoCompletedRenderer payload={response} />;
    case "TODO_DELETED":
      return <TodoDeletedRenderer payload={response} />;
    case "TODO_CONFIRM_REQUIRED":
      return <TodoCreatedRenderer payload={response} />;
    case "NOTIFICATION_LIST":
      return <NotificationListRenderer payload={response} />;
    case "NOTIFICATION_CREATED":
      return <NotificationCreatedRenderer payload={response} />;
    case "NOTIFICATION_DISABLED":
      return <NotificationDisabledRenderer payload={response} />;
    case "NOTIFICATION_CONFIRM_REQUIRED":
      return <NotificationCreatedRenderer payload={response} />;
    case "TEAMS_LIST":
      return <TeamsListRenderer payload={response} />;
    case "TEAM_LISTS":
      return <TeamListsRenderer payload={response} />;
    case "SITE_LISTS":
      return <SiteListsRenderer payload={response} />;
    case "LIST_ITEMS":
      return <ListItemsRenderer payload={response} />;
    case "SALES_SUMMARY":
      return <SalesSummaryRenderer payload={response} />;
    case "SALES_PIPELINE":
      return <SalesPipelineRenderer payload={response} />;
    case "SALES_PROJECT_LIST":
      return <SalesProjectListRenderer payload={response} />;
    case "SALES_PROJECT_DETAIL":
      return <SalesProjectDetailRenderer payload={response} />;
    case "SALES_COLLECTION_LIST":
      return <SalesCollectionListRenderer payload={response} />;
    case "SALES_AMOUNT_SUMMARY":
      return <SalesAmountSummaryRenderer payload={response} />;
    case "SALES_RANKING":
      return <SalesRankingRenderer payload={response} />;
    case "SALES_GROUP_SUMMARY":
      return <SalesGroupSummaryRenderer payload={response} />;
    case "SALES_RECOMMENDATIONS":
      return <SalesRecommendationsRenderer payload={response} />;
    case "DOCUMENT_SEARCH":
    case "DOCUMENT_CONTENT":
      return <GenericRenderer payload={response} />;
    default:
      console.log("UNMATCHED TYPE:", response.type, response);
      return <GenericRenderer payload={response} />;
  }
}
