```mermaid
flowchart TD
    A["사용자 질문"] --> B["sales-ingest-context"]
    B --> C["sales-plan"]
    C --> D["query shape classification"]

    D -->|summary| E["summary flow"]
    D -->|group_summary| F["group flow"]
    D -->|project_list| G["list flow"]
    D -->|project_lookup| H["project lookup flow"]

    E --> E1["merge previous scope"]
    E1 --> E2["normalize summary scope"]
    E2 --> E3["build query spec"]
    E3 --> E4["execute get_sales_summary"]
    E4 --> Z["response builder"]

    F --> F1["merge previous scope"]
    F1 --> F2["normalize group scope"]
    F2 --> F3["build query spec"]
    F3 --> F4["execute get_sales_group_summary"]
    F4 --> Z

    G --> G1["merge previous scope"]
    G1 --> G2["check semantic ambiguity"]
    G2 -->|clarification 필요| G3["semantic HITL"]
    G2 -->|통과| G4["normalize query scope"]
    G4 --> G5["build query spec"]
    G5 --> G6["execute query_sales_projects"]
    G6 --> Z

    H --> H1["extract target name + requested fields"]
    H1 --> H2["load/search project name candidates"]
    H2 --> H3["exact / partial / fuzzy ranking"]

    H3 -->|1건 확정| H4["resolve project"]
    H3 -->|복수 후보| H5["candidate HITL"]
    H3 -->|0건| H6["similar candidate suggestion HITL"]

    H5 --> H4
    H6 --> H4

    H4 --> H7["fetch project detail or narrowed query result"]
    H7 --> H8["field projection"]
    H8 --> Z

    Z --> Z1["natural language explanation"]
    Z1 --> Z2["card / list / detail payload"]
```