import Field from "../../components/common/Field";
import ResultCard from "../../components/common/ResultCard";
import "./SalesRenderer.css";

const numberFormatter = new Intl.NumberFormat("ko-KR");

function formatMoney(value) {
  const number = Number(value);
  return Number.isFinite(number) ? `${numberFormatter.format(number)}원` : "-";
}

function formatDate(value) {
  return value ? String(value).slice(0, 10) : "-";
}

function formatRate(value) {
  const number = Number(value);
  return Number.isFinite(number) ? `${numberFormatter.format(number)}%` : "-";
}

function Metric({ label, value, money = false }) {
  return (
    <div className="salesMetric">
      <div className="salesMetricLabel">{label}</div>
      <div className="salesMetricValue">{money ? formatMoney(value) : value ?? 0}</div>
    </div>
  );
}

function formatAnswerValue(answer) {
  if (!answer) return "-";
  if (answer.formatted_value != null) return answer.formatted_value;
  if (answer.value_type === "money") return formatMoney(answer.value);
  if (answer.value_type === "date") return formatDate(answer.value);
  if (answer.value_type === "rate") return formatRate(answer.value);
  return answer.value ?? "-";
}

function DirectAnswerCard({ answer, answers }) {
  const items = answers?.length ? answers : answer ? [answer] : [];
  if (items.length === 0) return null;

  return (
    <section className="salesDirectAnswer">
      {items.map((item) => (
        <div className="salesDirectAnswerItem" key={item.field ?? item.label}>
          <div className="salesDirectAnswerLabel">{item.label}</div>
          <div className="salesDirectAnswerValue">{formatAnswerValue(item)}</div>
        </div>
      ))}
    </section>
  );
}

function CountList({ title, values, amounts }) {
  const entries = Object.entries(values ?? {});
  if (entries.length === 0) return null;
  return (
    <section className="salesSection">
      <div className="salesSectionTitle">{title}</div>
      <div className="salesChips">
        {entries.map(([label, count]) => (
          <span className="salesChip" key={label}>
            {label} <strong>{numberFormatter.format(Number(count) || 0)}</strong>
            {amounts?.[label] != null && <small> · {formatMoney(amounts[label])}</small>}
          </span>
        ))}
      </div>
    </section>
  );
}

function CollectionSchedule({ schedules = [], matched = [], highlightFields = new Set() }) {
  const matchedTypes = new Set(matched.map((item) => item.type));
  const visible = schedules.filter((schedule) => Number(schedule.rate) > 0);
  if (visible.length === 0) return null;

  return (
    <div className="collectionSchedule">
      <div className="salesSectionTitle">지급 일정</div>
      {visible.map((schedule) => {
        const highlighted = matchedTypes.has(schedule.type) || [
          `${schedule.type}_rate`,
          `${schedule.type}_amount`,
          `${schedule.type}_due_date`,
          `${schedule.type}_collected_date`,
        ].some((field) => highlightFields.has(field));
        return (
          <div
            className={`collectionRow${highlighted ? " collectionRowHighlight" : ""}`}
            key={schedule.type}
          >
            <div>
              <strong>{schedule.label}</strong>
              <span>{formatRate(schedule.rate)}</span>
            </div>
            <div className="collectionAmount">{formatMoney(schedule.amount)}</div>
            <div>
              <span>{formatDate(schedule.due_date)}</span>
              <small>{schedule.collected_date ? `수금 ${formatDate(schedule.collected_date)}` : schedule.status}</small>
            </div>
          </div>
        );
      })}
    </div>
  );
}

function ProjectCard({ project, showCollection = false }) {
  const highlights = new Set(project.highlight_fields ?? []);
  const schedules = project.collection_schedules ?? [];
  const matched = project.matched_installments ?? [];

  return (
    <div className="dataItem salesProjectItem">
      <div className="salesProjectHeader">
        <div>
          <div className="itemTitle">{project.project_name || "사업명 미정"}</div>
          <div className="itemSubtitle">
            {project.customer_name || "고객사 미정"}
            {project.project_id ? ` · ${project.project_id}` : ""}
          </div>
        </div>
        {project.sales_stage && <span className="salesStage">{project.sales_stage}</span>}
      </div>

      <div className="salesProjectGrid">
        <Field label="담당자" highlight={highlights.has("owner_name")}>{project.owner_name}</Field>
        <Field label="부서" highlight={highlights.has("department")}>{project.department}</Field>
        <Field label="사업유형">{project.project_type}</Field>
        <Field label="우선순위" highlight={highlights.has("priority")}>{project.priority}</Field>
        <Field label="계약상태" highlight={highlights.has("contract_status")}>{project.contract_status}</Field>
        <Field label="수금상태" highlight={highlights.has("collection_status")}>{project.collection_status}</Field>
        <Field label="검수상태" highlight={highlights.has("inspection_status")}>{project.inspection_status}</Field>
        <Field label="사업금액" highlight={highlights.has("business_amount")}>{project.business_amount != null ? formatMoney(project.business_amount) : null}</Field>
        <Field label="입찰 마감" highlight={highlights.has("bid_due_date")}>{formatDate(project.bid_due_date)}</Field>
        <Field label="제안서 제출" highlight={highlights.has("proposal_due_date")}>{formatDate(project.proposal_due_date)}</Field>
        <Field label="계약 예정" highlight={highlights.has("contract_due_date")}>{formatDate(project.contract_due_date)}</Field>
        <Field label="계약일">{formatDate(project.contract_date)}</Field>
        <Field label="착수 예정" highlight={highlights.has("start_due_date")}>{formatDate(project.start_due_date)}</Field>
        <Field label="프로젝트 종료" highlight={highlights.has("project_end_date")}>{formatDate(project.project_end_date)}</Field>
        <Field label="지급조건">{project.payment_terms}</Field>
        <Field label="세금계산서 발행일">{formatDate(project.tax_invoice_date)}</Field>
      </div>

      {(showCollection || matched.length > 0) && (
        <CollectionSchedule schedules={schedules} matched={matched} highlightFields={highlights} />
      )}
      <Field label="비고">{project.memo}</Field>
    </div>
  );
}

function ProjectListBody({ data, showCollection = false }) {
  const projects = data.projects ?? [];
  const totalCount = data.count ?? data.project_count ?? projects.length;
  const returnedCount = data.returned_count ?? projects.length;
  return (
    <>
      {data.total_business_amount != null && (
        <div className="salesMetrics">
          <Metric label="대상 사업" value={totalCount} />
          <Metric label="총 사업금액" value={data.total_business_amount} money />
          <Metric label="평균 사업금액" value={data.average_business_amount} money />
          <Metric label="최대 사업금액" value={data.max_business_amount} money />
        </div>
      )}
      <CountList title="담당자별 분포" values={data.owner_counts} amounts={data.owner_amounts} />
      <div className="salesResultCount">
        총 {totalCount}건{returnedCount < totalCount ? ` 중 상위 ${returnedCount}건` : ""}
      </div>
      {projects.length === 0 ? (
        <div className="empty">조건에 해당하는 사업이 없습니다.</div>
      ) : (
        <div className="genericList">
          {projects.map((project, index) => (
            <ProjectCard
              project={project}
              showCollection={showCollection}
              key={project.project_id ?? index}
            />
          ))}
        </div>
      )}
    </>
  );
}

export function SalesSummaryRenderer({ payload }) {
  const data = payload?.data ?? {};
  return (
    <ResultCard badge="영업 분석" title={payload?.title || "전체 영업 현황"} message={payload?.message}>
      <div className="salesMetrics">
        <Metric label="전체 사업" value={data.total_projects} />
        <Metric label="전체 사업금액" value={data.total_business_amount} money />
        <Metric label="미수 예정금액" value={data.total_uncollected_amount} money />
      </div>
      <CountList title="사업 단계" values={data.stage_counts} amounts={data.stage_amounts} />
      <CountList title="계약 상태" values={data.contract_status_counts} />
      <CountList title="수금 상태" values={data.collection_status_counts} />
      <CountList title="검수 상태" values={data.inspection_status_counts} />
    </ResultCard>
  );
}

export function SalesPipelineRenderer({ payload }) {
  const data = payload?.data ?? {};
  return (
    <ResultCard badge="영업 분석" title={payload?.title || "사업 단계 현황"} message={payload?.message}>
      <div className="genericList">
        {(data.stages ?? []).map((stage) => (
          <div className="dataItem salesPipelineItem" key={stage.sales_stage}>
            <div><div className="itemTitle">{stage.sales_stage}</div><div className="itemSubtitle">{stage.count}건</div></div>
            <strong>{formatMoney(stage.business_amount)}</strong>
          </div>
        ))}
      </div>
    </ResultCard>
  );
}

export function SalesProjectListRenderer({ payload }) {
  return (
    <ResultCard badge="영업 사업 목록" title={payload?.title || "사업 조회 결과"} message={payload?.message}>
      <ProjectListBody data={payload?.data ?? {}} />
    </ResultCard>
  );
}

export function SalesCollectionListRenderer({ payload }) {
  const data = payload?.data ?? {};
  return (
    <ResultCard badge="수금 관리" title={payload?.title || "수금 일정"} message={payload?.message}>
      <div className="salesCallout">
        대상 금액 <strong>{formatMoney(data.total_expected_collection_amount ?? data.total_overdue_amount)}</strong>
      </div>
      <ProjectListBody data={data} showCollection />
    </ResultCard>
  );
}

export function SalesAmountSummaryRenderer({ payload }) {
  const data = payload?.data ?? {};
  const amount = data.total_business_amount ?? data.expected_revenue ?? data.total_expected_collection_amount;
  return (
    <ResultCard badge="금액 분석" title={payload?.title || "영업 금액 분석"} message={payload?.message}>
      <DirectAnswerCard answer={data.answer} />
      <div className="salesMetrics">
        <Metric label="대상 사업" value={data.count ?? data.project_count ?? 0} />
        <Metric label={data.expected_revenue != null ? "예상 수금액" : "사업금액 합계"} value={amount} money />
      </div>
      <ProjectListBody data={data} showCollection={data.expected_revenue != null} />
    </ResultCard>
  );
}

export function SalesRankingRenderer({ payload }) {
  const data = payload?.data ?? {};
  return (
    <ResultCard badge="금액 분석" title={payload?.title || "담당자별 순위"} message={payload?.message}>
      <div className="genericList">
        {(data.managers ?? []).map((manager, index) => (
          <div className="dataItem salesRankingRow" key={manager.owner_name}>
            <span className="salesRank">{index + 1}</span>
            <div><div className="itemTitle">{manager.owner_name}</div><div className="itemSubtitle">{manager.project_count}건</div></div>
            <strong>{formatMoney(manager.amount)}</strong>
          </div>
        ))}
      </div>
    </ResultCard>
  );
}

export function SalesGroupSummaryRenderer({ payload }) {
  const data = payload?.data ?? {};
  const legacyDepartments = (data.departments ?? []).map((item) => ({
    group: item.department,
    project_count: item.project_count,
    business_amount: item.amount,
  }));
  const groups = data.groups ?? legacyDepartments;
  const groupLabels = {
    department: "부서",
    owner_name: "담당자",
    sales_stage: "사업 단계",
    contract_status: "계약 상태",
    collection_status: "수금 상태",
    inspection_status: "검수 상태",
    priority: "우선순위",
    date: "날짜",
  };
  const groupLabel = groupLabels[data.group_by] ?? "구분";
  return (
    <ResultCard badge="영업 분석" title={payload?.title || `${groupLabel}별 영업 현황`} message={payload?.message}>
      <div className="salesMetrics">
        <Metric label="대상 사업" value={data.total_projects ?? 0} />
        <Metric label="그룹 수" value={groups.length} />
      </div>
      <div className="genericList">
        {groups.map((item, index) => (
          <div className="dataItem salesPipelineItem" key={`${item.group ?? "미정"}-${index}`}>
            <div>
              <div className="itemTitle">{item.group ?? "미정"}</div>
              <div className="itemSubtitle">{numberFormatter.format(Number(item.project_count) || 0)}건</div>
            </div>
            <div>
              <strong>{formatMoney(item.business_amount)}</strong>
              {item.uncollected_amount != null && (
                <div className="itemSubtitle">미수 {formatMoney(item.uncollected_amount)}</div>
              )}
            </div>
          </div>
        ))}
      </div>
    </ResultCard>
  );
}

export function SalesProjectDetailRenderer({ payload }) {
  const data = payload?.data ?? {};
  return (
    <ResultCard badge="영업 사업 상세" title={payload?.title || "사업 상세 정보"} message={payload?.message}>
      {!data.found || !data.project ? (
        <div className="empty">사업 정보를 찾지 못했습니다.</div>
      ) : (
        <>
          <DirectAnswerCard answer={data.answer} answers={data.answers} />
          <section className="salesSection">
            <div className="salesSectionTitle">참고 정보</div>
            <ProjectCard project={data.project} showCollection />
          </section>
        </>
      )}
    </ResultCard>
  );
}

export function SalesRecommendationsRenderer({ payload }) {
  const data = payload?.data ?? {};
  return (
    <ResultCard badge="영업 추천" title={payload?.title || "영업 추천 업무"} message={payload?.message}>
      <div className="genericList">
        {(data.recommendations ?? []).map((item, index) => (
          <div className={`dataItem salesRecommendation salesPriority-${item.priority || "normal"}`} key={`${item.project_id}-${index}`}>
            <div className="itemTitle">{item.project_name || "사업명 미정"}</div>
            <Field label="담당자">{item.owner_name}</Field>
            <Field label="추천 이유">{item.reason}</Field>
            <Field label="추천 업무">{item.suggested_action}</Field>
          </div>
        ))}
      </div>
    </ResultCard>
  );
}
