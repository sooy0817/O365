SALES_COLUMN_MAPPING = {
    "사업ID": "project_id",
    "사업명": "project_name",
    "고객사": "customer_name",
    "담당자": "owner_name",
    "부서": "department",
    "사업유형": "project_type",
    "사업단계": "sales_stage",
    "우선순위": "priority",
    "비고": "memo",
    "입찰마감일": "bid_due_date",
    "제안서 제출일": "proposal_due_date",
    "계약예정일": "contract_due_date",
    "계약일": "contract_date",
    "착수예정일": "start_due_date",
    "프로젝트 종료일": "project_end_date",
    "사업금액": "business_amount",
    "지급조건": "payment_terms",
    "선금비율": "advance_rate",
    "중도금비율": "interim_rate",
    "잔금비율": "balance_rate",
    "선금예정일": "advance_due_date",
    "선금수금일": "advance_collected_date",
    "중도금예정일": "interim_due_date",
    "중도금수금일": "interim_collected_date",
    "잔금예정일": "balance_due_date",
    "잔금수금일": "balance_collected_date",
    "계약상태": "contract_status",
    "수금상태": "collection_status",
    "검수상태": "inspection_status",
    "세금계산서 발행일": "tax_invoice_date",
}

SALES_REQUIRED_COLUMNS = frozenset(SALES_COLUMN_MAPPING)

SALES_STAGE_VALUES = (
    "리드",
    "제안준비",
    "제안완료",
    "입찰참여",
    "계약대기",
    "계약완료",
    "수행중",
    "검수중",
    "수금대기",
    "완료",
    "보류",
    "실패",
)

PAYMENT_TERMS_VALUES = (
    "선지급",
    "후지급",
    "분할지급",
    "검수후지급",
    "계약금+잔금",
)

PRIORITY_VALUES = ("높음", "보통", "낮음")
CONTRACT_STATUS_VALUES = ("예정", "진행중", "완료", "취소")
COLLECTION_STATUS_VALUES = ("수금전", "부분수금", "수금완료", "연체")
INSPECTION_STATUS_VALUES = ("미검수", "검수중", "검수완료", "반려")
