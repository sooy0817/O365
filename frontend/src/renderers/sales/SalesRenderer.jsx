import { useState } from "react";
import DetailGrid from "../../components/common/DetailGrid";
import Field from "../../components/common/Field";
import ResultCard from "../../components/common/ResultCard";
import "./SalesRenderer.css";

const numberFormatter = new Intl.NumberFormat("ko-KR");
const koreaDateFormatter = new Intl.DateTimeFormat("en-US", {
  timeZone: "Asia/Seoul",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
});

const DATE_FIELD_LABELS = {
  bid_due_date: "입찰마감",
  proposal_due_date: "제안서 제출",
  contract_due_date: "계약예정",
  contract_date: "계약일",
  start_due_date: "착수예정",
  project_end_date: "종료예정",
  advance_due_date: "선금 예정",
  interim_due_date: "중도금 예정",
  balance_due_date: "잔금 예정",
};

function formatNumber(value) {
  const number = Number(value);
  return Number.isFinite(number) ? numberFormatter.format(number) : "-";
}

function formatMoney(value) {
  const number = Number(value);
  return Number.isFinite(number) ? `${numberFormatter.format(number)}원` : "-";
}

function formatDate(value) {
  return value ? String(value).slice(0, 10) : "-";
}

function parseDateOnly(value) {
  if (!value) return null;
  const text = String(value).slice(0, 10);
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(text);
  if (!match) return null;
  const [, year, month, day] = match;
  return new Date(Number(year), Number(month) - 1, Number(day));
}

function startOfToday() {
  const parts = Object.fromEntries(
    koreaDateFormatter
      .formatToParts(new Date())
      .filter((part) => part.type !== "literal")
      .map((part) => [part.type, Number(part.value)]),
  );
  return new Date(parts.year, parts.month - 1, parts.day);
}

function dayDiffFromToday(value) {
  const target = parseDateOnly(value);
  if (!target) return null;
  const diffMs = target.getTime() - startOfToday().getTime();
  return Math.round(diffMs / (1000 * 60 * 60 * 24));
}

function formatDday(diff) {
  if (diff == null) return "D-Day";
  if (diff < 0) return `D+${Math.abs(diff)}`;
  if (diff === 0) return "D-Day";
  return `D-${diff}`;
}

function formatPercent(value, total) {
  const number = Number(value);
  const base = Number(total);
  if (!Number.isFinite(number) || !Number.isFinite(base) || base <= 0) {
    return "0%";
  }
  return `${Math.round((number / base) * 100)}%`;
}

function formatRate(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) {
    return "-";
  }
  return `${number}%`;
}

function toRatio(value, total) {
  const number = Number(value);
  const base = Number(total);
  if (!Number.isFinite(number) || !Number.isFinite(base) || base <= 0) {
    return 0;
  }
  return Math.max(0, Math.min(100, (number / base) * 100));
}

function getStatusTone(label = "") {
  if (["연체", "미수", "위험"].some((keyword) => String(label).includes(keyword))) {
    return "danger";
  }
  if (["예정", "대기", "임박"].some((keyword) => String(label).includes(keyword))) {
    return "warning";
  }
  if (["완료", "수금완료", "정상"].some((keyword) => String(label).includes(keyword))) {
    return "success";
  }
  return "neutral";
}

function getProjectStatusBadges(project) {
  const badges = [];

  // 사업 단계
  if (project.sales_stage) {
    badges.push({
      label: `단계 · ${project.sales_stage}`,
      tone: "primary",
    });
  }

  // 계약 상태
  if (project.contract_status) {
    badges.push({
      label: `계약 · ${project.contract_status}`,
      tone: getStatusTone(project.contract_status),
    });
  }

  // 수금 상태
  if (project.collection_status) {
    badges.push({
      label: `수금 · ${project.collection_status}`,
      tone: getStatusTone(project.collection_status),
    });
  }

  // 검수 상태
  if (project.inspection_status) {
    badges.push({
      label: `검수 · ${project.inspection_status}`,
      tone: getStatusTone(project.inspection_status),
    });
  }

  return badges;
}

function MetricCard({ label, value, helper, align = "left", icon }) {
  return (
    <div className={`metricCard metricCard-${align}`}>
      {icon && <div className="metricCardIcon">{icon}</div>}
      <div className="metricCardLabel">{label}</div>
      <div className="metricCardValue">{value}</div>
      {helper && <div className="metricCardHelper">{helper}</div>}
    </div>
  );
}

function SectionCard({ title, children, action }) {
  return (
    <section className="sectionCard">
      <div className="sectionCardHeader">
        <div className="sectionCardTitle">{title}</div>
        {action}
      </div>
      <div className="sectionCardBody">{children}</div>
    </section>
  );
}

function RatioBar({ value, total, tone = "primary" }) {
  return (
    <div className="ratioBar" aria-hidden="true">
      <div
        className={`ratioBarFill ratioBarFill-${tone}`}
        style={{ width: `${toRatio(value, total)}%` }}
      />
    </div>
  );
}

function StatusBadge({ label, tone }) {
  if (!label) return null;
  const resolvedTone = tone || getStatusTone(label);
  return <span className={`statusBadge statusBadge-${resolvedTone}`}>{label}</span>;
}

function getInstallmentLabels(type) {
  switch (type) {
    case "advance":
      return {
        name: "선금",
        dueField: "advance_due_date",
        collectedField: "advance_collected_date",
        amountField: "advance_amount",
      };
    case "interim":
      return {
        name: "중도금",
        dueField: "interim_due_date",
        collectedField: "interim_collected_date",
        amountField: "interim_amount",
      };
    case "balance":
      return {
        name: "잔금",
        dueField: "balance_due_date",
        collectedField: "balance_collected_date",
        amountField: "balance_amount",
      };
    default:
      return null;
  }
}

function getUncollectedInstallmentContext(payload) {
  const data = payload?.data ?? {};
  const queryContext = data.query_context ?? {};
  const filters = data.filters ?? {};
  const installmentType = queryContext.installment_type ?? filters.installment_type;
  const uncollectedOnly =
    queryContext.uncollected_only ?? filters.uncollected_only ?? false;
  if (!installmentType || !uncollectedOnly) return null;
  return getInstallmentLabels(installmentType);
}

function getUncollectedInstallmentStatus(project, installment) {
  const dueDate = project?.[installment.dueField];
  const collectedDate = project?.[installment.collectedField];
  if (collectedDate) {
    return {
      badge: `${installment.name} 수금 완료`,
      tone: "success",
      helper: "수금일이 입력되어 있습니다.",
    };
  }

  const diff = dayDiffFromToday(dueDate);
  if (diff == null) {
    return {
      badge: `${installment.name} 미수`,
      tone: "warning",
      helper: "예정일 없음",
    };
  }
  if (diff < 0) {
    return {
      badge: `${installment.name} 미수 · D+${Math.abs(diff)}`,
      tone: "danger",
      helper: `예정일 ${Math.abs(diff)}일 경과`,
    };
  }
  if (diff === 0) {
    return {
      badge: `${installment.name} 미수 · D-Day`,
      tone: "warning",
      helper: "오늘 예정, 수금일 없음",
    };
  }
  return {
    badge: `${installment.name} 미수 예정 · D-${diff}`,
    tone: "warning",
    helper: `예정일까지 ${diff}일 남음, 수금일 없음`,
  };
}

function InstallmentInsightFields({ project, installment }) {
  const status = getUncollectedInstallmentStatus(project, installment);
  return (
    <>
      <div>{installment.name} 예정일 {formatDate(project?.[installment.dueField])}</div>
      <div>{installment.name} 수금일 {formatDate(project?.[installment.collectedField])}</div>
      <div>{installment.name} 금액 {formatMoney(project?.[installment.amountField])}</div>
      <div>{installment.name} 상태 {status.helper}</div>
    </>
  );
}

function ProjectFieldAnswer({ answer, answers }) {
  const items = answers?.length ? answers : answer ? [answer] : [];
  if (items.length === 0) return null;

  return (
    <div className="projectFieldAnswer">
      {items.map((item) => (
        <div className="projectFieldAnswerItem" key={item.field ?? item.label}>
          <div className="projectFieldAnswerLabel">{item.label}</div>
          <div className="projectFieldAnswerValue">
            {item.formatted_value ??
              (item.value_type === "money" ? formatMoney(item.value) : item.value ?? "-")}
          </div>
        </div>
      ))}
    </div>
  );
}

function ProjectSummaryRow({ project }) {
  return (
    <div className="projectSummaryRow">
      <MetricCard label="담당자" value={project.owner_name || "-"} />
      <MetricCard
        label="사업금액"
        value={project.business_amount != null ? formatMoney(project.business_amount) : "-"}
      />
      <MetricCard label="계약상태" value={project.contract_status || "-"} />
      <MetricCard label="수금상태" value={project.collection_status || "-"} />
    </div>
  );
}

function CollectionScheduleSection({ schedules = [] }) {
  const visible = schedules.filter((schedule) => Number(schedule.rate) > 0);
  if (visible.length === 0) return null;

  return (
    <SectionCard title="수금 일정">
      <div className="dataTableWrap">
        <table className="dataTable">
          <thead>
            <tr>
              <th>구분</th>
              <th>비율</th>
              <th className="numericCell">예정금액</th>
              <th>예정일</th>
              <th>상태</th>
            </tr>
          </thead>
          <tbody>
            {visible.map((schedule) => (
              <tr key={schedule.type}>
                <td>{schedule.label}</td>
                <td>{Number(schedule.rate) || 0}%</td>
                <td className="numericCell">{formatMoney(schedule.amount)}</td>
                <td>{formatDate(schedule.due_date)}</td>
                <td>
                  <StatusBadge label={schedule.status} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </SectionCard>
  );
}

function ProjectDetailCard({ project }) {
  const highlights = new Set(project.highlight_fields ?? []);

  return (
    <div className={`projectDetailCard${highlights.size > 0 ? " projectDetailCard-highlighted" : ""}`}>
      <div className="projectDetailHeader">
        <div>
          <div className="projectDetailTitle">{project.project_name || "사업명 미정"}</div>
          <div className="projectDetailMeta">
            {project.customer_name || "고객사 미정"}
            {project.project_id ? ` · ${project.project_id}` : ""}
          </div>
        </div>
        <div className="projectDetailBadges">
          {project.sales_stage && <StatusBadge label={project.sales_stage} tone="primary" />}
          {project.contract_status && <StatusBadge label={project.contract_status} />}
        </div>
      </div>

      <ProjectSummaryRow project={project} />

      <SectionCard title="상세 정보">
        <DetailGrid compact>
          <Field label="부서" highlight={highlights.has("department")}>
            {project.department}
          </Field>
          <Field label="사업유형">{project.project_type}</Field>
          <Field label="우선순위" highlight={highlights.has("priority")}>
            {project.priority}
          </Field>
          <Field label="검수상태" highlight={highlights.has("inspection_status")}>
            {project.inspection_status}
          </Field>
          <Field label="입찰마감" highlight={highlights.has("bid_due_date")}>
            {formatDate(project.bid_due_date)}
          </Field>
          <Field label="제안서 제출" highlight={highlights.has("proposal_due_date")}>
            {formatDate(project.proposal_due_date)}
          </Field>
          <Field label="계약일">{formatDate(project.contract_date)}</Field>
          <Field label="계약예정" highlight={highlights.has("contract_due_date")}>
            {formatDate(project.contract_due_date)}
          </Field>
          <Field label="착수예정" highlight={highlights.has("start_due_date")}>
            {formatDate(project.start_due_date)}
          </Field>
          <Field label="종료예정" highlight={highlights.has("project_end_date")}>
            {formatDate(project.project_end_date)}
          </Field>
          <Field label="세금계산서">{formatDate(project.tax_invoice_date)}</Field>
          <Field label="지급조건">{project.payment_terms}</Field>
        </DetailGrid>
        <Field label="비고">{project.memo}</Field>
      </SectionCard>

      <CollectionScheduleSection schedules={project.collection_schedules ?? []} />
    </div>
  );
}

function buildStatusRows(counts = {}, amounts = {}, totalCount = 0, totalAmount = 0) {
  return Object.entries(counts).map(([label, count]) => ({
    label,
    count: Number(count) || 0,
    amount: Number(amounts?.[label]) || 0,
    ratio: formatPercent(count, totalCount),
    amountRatioValue: toRatio(amounts?.[label], totalAmount),
  }));
}

function SummaryStatusTable({ title, rows, totalCount, totalAmount, tone = "primary", collapsible = false }) {
  const [expanded, setExpanded] = useState(false);
  
  if (rows.length === 0) return null;

  // 금액 기준으로 정렬
  const sortedRows = [...rows].sort((a, b) => b.amount - a.amount);
  const displayRows = collapsible && !expanded ? sortedRows.slice(0, 5) : sortedRows;
  const hiddenCount = collapsible ? sortedRows.length - 5 : 0;

  return (
    <SectionCard 
      title={title}
      action={
        collapsible && hiddenCount > 0 ? (
          <button 
            className="sectionAction"
            onClick={() => setExpanded(!expanded)}
          >
            {expanded ? '접기' : `+${hiddenCount}개 더보기`}
          </button>
        ) : null
      }
    >
      <div className="dataTableWrap">
        <table className="dataTable">
          <thead>
            <tr>
              <th>구분</th>
              <th className="numericCell">건수</th>
              <th className="numericCell">금액</th>
              <th>비율</th>
            </tr>
          </thead>
          <tbody>
            {displayRows.map((row) => (
              <tr key={row.label}>
                <td>{row.label}</td>
                <td className="numericCell">{formatNumber(row.count)}</td>
                <td className="numericCell">{row.amount > 0 ? formatMoney(row.amount) : "-"}</td>
                <td>
                  <div className="ratioCell">
                    <span className="ratioCellText">{row.ratio}</span>
                    <RatioBar value={row.amount || row.count} total={row.amount > 0 ? totalAmount : totalCount} tone={tone} />
                  </div>
                </td>
              </tr>
            ))}
            <tr className="dataTableTotalRow">
              <td>합계</td>
              <td className="numericCell">{formatNumber(totalCount)}</td>
              <td className="numericCell">{formatMoney(totalAmount)}</td>
              <td>100%</td>
            </tr>
          </tbody>
        </table>
      </div>
    </SectionCard>
  );
}

function SalesSummaryDashboard({ payload }) {
  const data = payload?.data ?? {};
  const totalCount = Number(data.total_projects) || 0;
  const totalAmount = Number(data.total_business_amount) || 0;
  const contractRows = buildStatusRows(
    data.contract_status_counts,
    data.contract_status_amounts,
    totalCount,
    totalAmount,
  );
  const collectionRows = buildStatusRows(
    data.collection_status_counts,
    data.collection_status_amounts,
    totalCount,
    totalAmount,
  );
  const stageRows = buildStatusRows(
    data.stage_counts,
    data.stage_amounts,
    totalCount,
    totalAmount,
  );

  return (
    <ResultCard
      badge="영업 분석"
      title={payload?.title || "전체 영업 현황 요약"}
      message={payload?.message}
      className="salesResultCard"
    >
      <div className="salesMetricsGrid salesMetricsGrid-4">
        <MetricCard label="전체 사업 수" value={`${formatNumber(totalCount)}건`} />
        <MetricCard label="전체 사업금액" value={formatMoney(totalAmount)} />
        <MetricCard
          label="예상 수금액"
          value={formatMoney(data.total_expected_collection_amount)}
        />
        <MetricCard
          label="미수/연체 금액"
          value={formatMoney(data.total_overdue_amount ?? data.total_uncollected_amount)}
        />
      </div>

      <SummaryStatusTable
        title="계약상태 요약"
        rows={contractRows}
        totalCount={totalCount}
        totalAmount={totalAmount}
      />

      <SummaryStatusTable
        title="수금상태 요약"
        rows={collectionRows}
        totalCount={totalCount}
        totalAmount={totalAmount}
        tone="warning"
      />

      <SummaryStatusTable
        title="사업단계 요약"
        rows={stageRows}
        totalCount={totalCount}
        totalAmount={totalAmount}
        collapsible={true}
      />
    </ResultCard>
  );
}

function GroupSummaryTable({ payload, groups, title }) {
  const totalProjects = Number(payload?.data?.total_projects) || 0;
  const totalAmount = groups.reduce(
    (sum, item) => sum + (Number(item.business_amount) || 0),
    0,
  );
  const maxAmount = Math.max(
    ...groups.map((item) => Number(item.business_amount) || 0),
    0,
  );

  return (
    <ResultCard
      badge="그룹 비교"
      title={title}
      message={payload?.message}
      className="salesResultCard"
    >
      <SectionCard title="그룹 비교">
        <div className="dataTableWrap">
          <table className="dataTable">
            <thead>
              <tr>
                <th>사업단계</th>
                <th className="numericCell">건수</th>
                <th className="numericCell">금액</th>
                <th>비율</th>
                <th>주요 상태</th>
              </tr>
            </thead>
            <tbody>
              {groups.map((item) => {
                const amount = Number(item.business_amount) || 0;
                const isLargest = amount === maxAmount && maxAmount > 0;
                const mainStatus =
                  Number(item.overdue_count) > 0
                    ? `연체 ${item.overdue_count}건`
                    : `${item.top_collection_status || "미정"} ${item.top_collection_status_count || 0}건`;

                return (
                  <tr key={item.group}>
                    <td>
                      <div className="groupCell">
                        <span>{item.group || "미정"}</span>
                        {isLargest && <StatusBadge label="최대" tone="primary" />}
                      </div>
                    </td>
                    <td className="numericCell">{formatNumber(item.project_count)}건</td>
                    <td className="numericCell">{formatMoney(amount)}</td>
                    <td>
                      <div className="ratioCell">
                        <span>{formatPercent(amount, totalAmount)}</span>
                        <RatioBar value={amount} total={totalAmount} />
                      </div>
                    </td>
                    <td>{mainStatus}</td>
                  </tr>
                );
              })}
              <tr className="dataTableTotalRow">
                <td>합계</td>
                <td className="numericCell">{formatNumber(totalProjects)}건</td>
                <td className="numericCell">{formatMoney(totalAmount)}</td>
                <td>100%</td>
                <td />
              </tr>
            </tbody>
          </table>
        </div>
      </SectionCard>
    </ResultCard>
  );
}

function buildCollectionRows(projects = []) {
  return projects.flatMap((project) =>
    (project.matched_installments ?? []).map((schedule) => ({
      key: `${project.project_id}-${schedule.type}-${schedule.due_date}`,
      project_name: project.project_name,
      customer_name: project.customer_name,
      due_date: schedule.due_date,
      amount: schedule.amount,
      status: schedule.status,
      owner_name: project.owner_name,
    })),
  );
}

function CollectionSummaryTable({ payload }) {
  const data = payload?.data ?? {};
  const projects = data.projects ?? [];
  const rows = buildCollectionRows(projects);
  const overdueRows = rows.filter((row) => ["연체", "미수"].some((item) => row.status?.includes(item)));

  return (
    <ResultCard
      badge="수금 분석"
      title={payload?.title || "수금/미수 분석"}
      message={payload?.message}
      className="salesResultCard"
    >
      <div className="salesMetricsGrid salesMetricsGrid-4">
        <MetricCard
          label="총 예정 수금액"
          value={formatMoney(data.total_expected_collection_amount ?? data.total_overdue_amount)}
        />
        <MetricCard label="수금 완료" value={formatMoney(0)} />
        <MetricCard
          label="미수/연체"
          value={formatMoney(
            overdueRows.reduce((sum, row) => sum + (Number(row.amount) || 0), 0),
          )}
        />
        <MetricCard label="이번 달 예정 건수" value={`${formatNumber(rows.length)}건`} />
      </div>

      <SectionCard title="수금 예정/리스크 목록">
        <div className="dataTableWrap">
          <table className="dataTable">
            <thead>
              <tr>
                <th>사업명</th>
                <th>고객사</th>
                <th>예정일</th>
                <th className="numericCell">예정금액</th>
                <th>수금상태</th>
                <th>담당자</th>
              </tr>
            </thead>
            <tbody>
              {rows.length === 0 ? (
                <tr>
                  <td colSpan={6} className="emptyTableCell">
                    조회된 수금 항목이 없습니다.
                  </td>
                </tr>
              ) : (
                rows.map((row, index) => {
                  const project = projects[Math.floor(index / ((projects[index]?.matched_installments ?? []).length || 1))];
                  const highlights = new Set(project?.highlight_fields ?? []);
                  
                  return (
                    <tr key={row.key}>
                      <td className={highlights.has("project_name") ? "highlighted" : ""}>
                        {row.project_name || "-"}
                      </td>
                      <td className={highlights.has("customer_name") ? "highlighted" : ""}>
                        {row.customer_name || "-"}
                      </td>
                      <td className={highlights.has("collection_schedules") ? "highlighted" : ""}>
                        {formatDate(row.due_date)}
                      </td>
                      <td className={`numericCell${highlights.has("collection_schedules") ? " highlighted" : ""}`}>
                        {formatMoney(row.amount)}
                      </td>
                      <td>
                        <StatusBadge label={row.status} />
                      </td>
                      <td className={highlights.has("owner_name") ? "highlighted" : ""}>
                        {row.owner_name || "-"}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </SectionCard>
    </ResultCard>
  );
}

function getDeadlineItems(projects = [], dateField) {
  return projects
    .map((project) => {
      const dateValue = project?.[dateField];
      if (!dateValue) return null;

      const diff = dayDiffFromToday(dateValue);

      return {
        ...project,
        deadlineType: DATE_FIELD_LABELS[dateField] || dateField,
        dday: diff,
        dateValue,
      };
    })
    .filter(Boolean)
    .sort((a, b) => a.dday - b.dday);
}

function DeadlineTimeline({ payload }) {
  const data = payload?.data ?? {};
  const dateField = data?.date_field || data?.filters?.date_field;
  const dataHighlightFields = Array.isArray(data.highlight_fields)
    ? data.highlight_fields
    : [];
  const dataDisplayFields = Array.isArray(data.display_fields)
    ? data.display_fields
    : [];
  const items = getDeadlineItems(data.projects ?? [], dateField);

  return (
    <ResultCard
      badge="일정 분석"
      title={payload?.title || "마감/일정 분석"}
      message={payload?.message}
      className="salesResultCard"
    >
      <SectionCard title="우선순위 일정">
        <div className="timelineList">
          {items.length === 0 ? (
            <div className="empty">조회된 일정이 없습니다.</div>
          ) : (
            items.map((item) => {
              const highlights = new Set(
                Array.isArray(item.highlight_fields)
                  ? item.highlight_fields
                  : dataHighlightFields,
              );
              const displayFields = Array.isArray(item.display_fields)
                ? item.display_fields
                : dataDisplayFields;
              const displayFieldSet = new Set(displayFields);
              const shouldShowField = (fieldName) =>
                displayFieldSet.size === 0 || displayFieldSet.has(fieldName);
              
              return (
                <div 
                  className={`timelineItem${highlights.size > 0 ? " timelineItem-highlighted" : ""}`} 
                  key={`${item.project_id}-${item.dateValue}`}
                >
                  <div className="timelineBadgeColumn">
                    <StatusBadge
                      label={formatDday(item.dday)}
                      tone={item.dday <= 3 ? "danger" : item.dday <= 7 ? "warning" : "neutral"}
                    />
                  </div>
                  <div className="timelineContent">
                    <div className={`timelineTitle${highlights.has("project_name") ? " highlighted" : ""}`}>
                      {item.project_name || "사업명 미정"}
                    </div>
                    <div className="timelineMeta">
                      <span className={highlights.has(dateField) ? "highlighted" : ""}>
                        {item.deadlineType} · {formatDate(item.dateValue)}
                      </span>
                      {" · "}
                      <span className={highlights.has("owner_name") ? "highlighted" : ""}>
                        {item.owner_name || "담당자 미정"}
                      </span>
                      {shouldShowField("business_amount") ? (
                        <>
                          {" · "}
                          <span className={highlights.has("business_amount") ? "highlighted" : ""}>
                            사업금액 {formatMoney(item.business_amount)}
                          </span>
                        </>
                      ) : null}
                    </div>
                  </div>
                  <div className="timelineStatus">
                    <StatusBadge label={item.contract_status || item.sales_stage || "확인 필요"} />
                  </div>
                </div>
              );
            })
          )}
        </div>
      </SectionCard>
    </ResultCard>
  );
}

function isDeadlinePayload(payload) {
  const data = payload?.data ?? {};
  const dateField = data?.date_field || data?.filters?.date_field;
  const sortField = data?.sort_field || data?.filters?.sort_field;
  if (sortField && sortField !== dateField) {
    return false;
  }
  return Boolean(dateField && DATE_FIELD_LABELS[dateField]);
}

function getMatchedInstallmentBadges(project) {
  const schedules = project?.matched_installments ?? [];

  return schedules.map((item) => {
    const label = item.label || getInstallmentLabels(item.type)?.name || item.type;
    const status = item.status || "확인 필요";
    const diff = dayDiffFromToday(item.due_date);

    if (status.includes("연체") || diff < 0) {
      return {
        label: `${label} 미수 · D+${Math.abs(diff ?? 0)}`,
        tone: "danger",
      };
    }

    if (status.includes("미수")) {
      return {
        label: `${label} 미수`,
        tone: "warning",
      };
    }

    if (status.includes("완료")) {
      return {
        label: `${label} 완료`,
        tone: "success",
      };
    }

    return {
      label: `${label} ${status}`,
      tone: getStatusTone(status),
    };
  });
}



function ProjectListCards({ payload }) {
  const projects = payload?.data?.projects ?? [];
  const dataDisplayFields = Array.isArray(payload?.data?.display_fields)
    ? payload.data.display_fields
    : [];
  const dataHighlightFields = Array.isArray(payload?.data?.highlight_fields)
    ? payload.data.highlight_fields
    : [];
  const dataRecommendedFields = Array.isArray(payload?.data?.recommended_fields)
    ? payload.data.recommended_fields
    : [];
  const dataBaselineFields = Array.isArray(payload?.data?.baseline_fields)
    ? payload.data.baseline_fields
    : [];
  const installment = getUncollectedInstallmentContext(payload);

  return (
    <ResultCard
      badge="사업 목록"
      title={payload?.title || "사업 조회 결과"}
      message={payload?.message}
      className="salesResultCard"
    >
      <div className="projectListCards">
        {projects.length === 0 ? (
          <div className="empty">조건에 맞는 사업이 없습니다.</div>
        ) : (
          projects.map((project, index) => {
            const highlights = new Set(
              Array.isArray(project.highlight_fields)
                ? project.highlight_fields
                : dataHighlightFields,
            );
            const recommendedFields = new Set(
              Array.isArray(project.recommended_fields)
                ? project.recommended_fields
                : dataRecommendedFields,
            );
            const baselineFields = new Set(
              Array.isArray(project.baseline_fields)
                ? project.baseline_fields
                : dataBaselineFields,
            );
            const displayFields = Array.isArray(project.display_fields)
              ? project.display_fields
              : dataDisplayFields;
            const displayFieldSet = new Set(displayFields);
            const projectStatusBadges = getProjectStatusBadges(project);
            const matchedInstallmentBadges = getMatchedInstallmentBadges(project);

            const installmentStatus = installment
              ? getUncollectedInstallmentStatus(project, installment)
              : null;

            const badges = installmentStatus
              ? [
                  {
                    label: installmentStatus.badge,
                    tone: installmentStatus.tone,
                  },
                  ...projectStatusBadges,
                ]
              : [
                  ...projectStatusBadges,
                  ...matchedInstallmentBadges,
                ];

            const riskCollectionSchedules = (project.collection_schedules ?? []).filter(
              (item) =>
                item.status?.includes("연체") ||
                item.status?.includes("미수") ||
                item.status?.includes("예정") ||
                project.collection_status === "연체" ||
                project.collection_status === "미수" ||
                project.collection_status === "부분수금",
            );

            const visibleCollectionSchedules =
              project.matched_installments?.length
                ? project.matched_installments
                : riskCollectionSchedules.length
                  ? riskCollectionSchedules
                  : [];

            const shouldShowField = (fieldName) =>
              displayFieldSet.size === 0 || displayFieldSet.has(fieldName);
            const shouldShowCollectionSchedules =
              installment ||
              shouldShowField("collection_schedules") ||
              ["advance", "interim", "balance"].some(
                (type) =>
                  shouldShowField(`${type}_due_date`) ||
                  shouldShowField(`${type}_amount`),
              );

            const detailItems = [];
            const detailRoleFor = (fieldName) => {
              if (highlights.has(fieldName)) return "requested";
              if (recommendedFields.has(fieldName)) return "recommended";
              if (baselineFields.has(fieldName)) return "baseline";
              return "display";
            };
            const pushDetailItem = (fieldName, label, value) => {
              if (!shouldShowField(fieldName)) return;
              detailItems.push([fieldName, label, value, detailRoleFor(fieldName)]);
            };
            pushDetailItem("owner_name", "담당자", project.owner_name || "-");
            pushDetailItem("department", "부서", project.department || "-");
            pushDetailItem("contract_date", "계약일", formatDate(project.contract_date));
            pushDetailItem("contract_due_date", "계약예정", formatDate(project.contract_due_date));
            pushDetailItem("bid_due_date", "입찰 마감", formatDate(project.bid_due_date));
            pushDetailItem("proposal_due_date", "제안서 제출", formatDate(project.proposal_due_date));
            pushDetailItem("start_due_date", "착수 예정일", formatDate(project.start_due_date));
            pushDetailItem("project_end_date", "프로젝트 종료일", formatDate(project.project_end_date));
            pushDetailItem("collection_status", "수금상태", project.collection_status || "-");
            pushDetailItem("contract_status", "계약상태", project.contract_status || "-");
            pushDetailItem("business_amount", "사업금액", formatMoney(project.business_amount));
            pushDetailItem("advance_rate", "선금 비율", formatRate(project.advance_rate));
            pushDetailItem("interim_rate", "중도금 비율", formatRate(project.interim_rate));
            pushDetailItem("balance_rate", "잔금 비율", formatRate(project.balance_rate));

            detailItems.sort((a, b) => {
              const rank = {
                requested: 0,
                recommended: 1,
                baseline: 2,
                display: 3,
              };
              return rank[a[3]] - rank[b[3]];
            });

            return (
              <div 
                className={`projectListCard${highlights.size > 0 ? " projectListCard-highlighted" : ""}`} 
                key={project.project_id ?? index}
              >
                {badges.length > 0 && (
                  <div className="projectListCardBadgeRow">
                    {badges.map((badge) => (
                      <StatusBadge
                        key={badge.label}
                        label={badge.label}
                        tone={badge.tone}
                      />
                    ))}
                  </div>
                )}
                <div className="projectListCardHeader">
                  <div>
                    <div className={`projectListCardTitle${highlights.has("project_name") ? " highlighted" : ""}`}>
                      {project.project_name || "사업명 미정"}
                    </div>
                    <div className="projectListCardMeta">
                      <span className={highlights.has("customer_name") ? "highlighted" : ""}>
                        {project.customer_name || "고객사 미정"}
                      </span>
                      {project.project_id ? ` · ${project.project_id}` : ""}
                    </div>
                  </div>

                  <StatusBadge
                    label={project.contract_status || project.sales_stage || "미정"}
                  />
                </div>

                <div className="projectListCardGrid">
                  {detailItems.map(([fieldKey, label, value, role]) => (
                    <div
                      key={fieldKey}
                      className={[
                        highlights.has(fieldKey) ? "highlighted" : "",
                        role === "recommended" ? "projectListCardDetail-recommended" : "",
                      ]
                        .filter(Boolean)
                        .join(" ")}
                    >
                      {label} {value || "-"}
                    </div>
                  ))}

                  {installment ? (
                    <InstallmentInsightFields
                      project={project}
                      installment={installment}
                    />
                  ) : shouldShowCollectionSchedules && visibleCollectionSchedules.length > 0 ? (
                    visibleCollectionSchedules.map((item) => (
                      <div 
                        key={`${item.type}-${item.due_date}-${item.status}`}
                        className={highlights.has("collection_schedules") || highlights.has(`${item.type}_due_date`) ? "highlighted" : ""}
                      >
                        {(item.label || getInstallmentLabels(item.type)?.name || item.type)} 예정
                        {" · "}
                        {formatDate(item.due_date)}
                        {" · "}
                        {formatMoney(item.amount)}
                      </div>
                    ))
                  ) : (
                    <>
                      {displayFieldSet.size === 0 && (
                        <>
                          <div className={highlights.has("proposal_due_date") ? "highlighted" : ""}>
                            제안서 제출 {formatDate(project.proposal_due_date)}
                          </div>
                          <div className={highlights.has("contract_due_date") ? "highlighted" : ""}>
                            계약예정일 {formatDate(project.contract_due_date)}
                          </div>
                        </>
                      )}
                    </>
                  )}
                </div>
              </div>
            );
          })
        )}
      </div>
    </ResultCard>
  );
}

export function SalesSummaryRenderer({ payload }) {
  return <SalesSummaryDashboard payload={payload} />;
}

export function SalesPipelineRenderer({ payload }) {
  const stages = (payload?.data?.stages ?? []).map((stage) => ({
    group: stage.sales_stage,
    project_count: stage.count,
    business_amount: stage.business_amount,
    top_collection_status: "단계 집계",
    top_collection_status_count: stage.count,
    overdue_count: 0,
  }));

  return (
    <GroupSummaryTable
      payload={payload}
      groups={stages}
      title={payload?.title || "사업 단계별 현황"}
    />
  );
}

export function SalesProjectListRenderer({ payload }) {
  return isDeadlinePayload(payload) ? (
    <DeadlineTimeline payload={payload} />
  ) : (
    <ProjectListCards payload={payload} />
  );
}

export function SalesCollectionListRenderer({ payload }) {
  return <ProjectListCards payload={payload} />;
}

export function SalesAmountSummaryRenderer({ payload }) {
  const data = payload?.data ?? {};

  return (
    <ResultCard
      badge="금액 분석"
      title={payload?.title || "금액 분석"}
      message={payload?.message}
      className="salesResultCard"
    >
      <ProjectFieldAnswer answer={data.answer} answers={data.answers} />
      <div className="salesMetricsGrid salesMetricsGrid-2">
        <MetricCard
          label="대상 사업 수"
          value={`${formatNumber(data.count ?? data.project_count ?? 0)}건`}
        />
        <MetricCard
          label="합계 금액"
          value={formatMoney(
            data.total_business_amount ??
              data.expected_revenue ??
              data.total_expected_collection_amount,
          )}
        />
      </div>
      <ProjectListCards payload={payload} />
    </ResultCard>
  );
}

export function SalesRankingRenderer({ payload }) {
  const rows = payload?.data?.managers ?? [];

  return (
    <ResultCard
      badge="순위 분석"
      title={payload?.title || "담당자 순위"}
      message={payload?.message}
      className="salesResultCard"
    >
      <SectionCard title="담당자별 순위">
        <div className="dataTableWrap">
          <table className="dataTable">
            <thead>
              <tr>
                <th>순위</th>
                <th>담당자</th>
                <th className="numericCell">건수</th>
                <th className="numericCell">금액</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((item, index) => (
                <tr key={item.owner_name ?? index}>
                  <td>{index + 1}</td>
                  <td>{item.owner_name || "미정"}</td>
                  <td className="numericCell">{formatNumber(item.project_count)}건</td>
                  <td className="numericCell">{formatMoney(item.amount)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </SectionCard>
    </ResultCard>
  );
}

export function SalesGroupSummaryRenderer({ payload }) {
  return (
    <GroupSummaryTable
      payload={payload}
      groups={payload?.data?.groups ?? []}
      title={payload?.title || "그룹별 영업 현황"}
    />
  );
}

export function SalesProjectDetailRenderer({ payload }) {
  const data = payload?.data ?? {};

  return (
    <ResultCard
      badge="사업 상세"
      title={payload?.title || "사업 상세 조회"}
      message={payload?.message}
      className="salesResultCard"
    >
      {!data.found || !data.project ? (
        <div className="empty">사업 정보를 찾지 못했습니다.</div>
      ) : (
        <>
          <ProjectFieldAnswer answer={data.answer} answers={data.answers} />
          <ProjectDetailCard project={data.project} />
        </>
      )}
    </ResultCard>
  );
}

export function SalesRecommendationsRenderer({ payload }) {
  const rows = payload?.data?.recommendations ?? [];

  return (
    <ResultCard
      badge="추천"
      title={payload?.title || "영업 추천 업무"}
      message={payload?.message}
      className="salesResultCard"
    >
      <div className="projectListCards">
        {rows.map((item, index) => (
          <div className="projectListCard" key={`${item.project_id}-${index}`}>
            <div className="projectListCardHeader">
              <div>
                <div className="projectListCardTitle">{item.project_name || "사업명 미정"}</div>
                <div className="projectListCardMeta">{item.owner_name || "담당자 미정"}</div>
              </div>
              <StatusBadge label={item.priority || "normal"} />
            </div>
            <div className="recommendationText">
              <strong>이유</strong> {item.reason}
            </div>
            <div className="recommendationText">
              <strong>추천 업무</strong> {item.suggested_action}
            </div>
          </div>
        ))}
      </div>
    </ResultCard>
  );
}
