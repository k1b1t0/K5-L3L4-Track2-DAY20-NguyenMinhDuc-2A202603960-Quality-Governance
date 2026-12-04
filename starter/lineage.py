from collections import defaultdict, deque

from lib.runevent import column_lineage_facet, dataset, to_wire
from lib.types import ColumnEdge, ColumnRef, DatasetRef, ImpactResult, RunContext


def reachable(origin: ColumnRef, edges: set[ColumnEdge]) -> dict[ColumnRef, list[ColumnRef]]:
    """Cấp sẵn: duyệt theo chiều rộng, trả {cột tới được: đường đi từ origin}, kể cả origin."""
    neighbors = defaultdict(list)
    for edge in sorted(edges):
        neighbors[edge.source].append(edge.target)
    visited = {origin: [origin]}
    queue = deque([origin])
    while queue:
        node = queue.popleft()
        for child in neighbors[node]:
            if child not in visited:
                visited[child] = visited[node] + [child]
                queue.append(child)
    return visited


def build_run_event(context: RunContext, event_type: str, inputs: list[DatasetRef],
                    outputs: list[DatasetRef], column_edges: list[ColumnEdge]) -> dict:
    """Nhận ngữ cảnh run, loại sự kiện, danh sách dataset vào, ra và cạnh cấp cột.
    Trả đối tượng RunEvent hợp lệ theo schema OpenLineage kèm facet thích hợp.
    FAIL và START không công bố output thành công. Dataset thiếu version bỏ qua facet version.
    Một job thành công có 2 sự kiện chung runId, START và COMPLETE, với input có thể mang delta:14.
    Helper: dataset(ref) hoặc dataset(ref, column_lineage_facet(ref, column_edges)) và
    to_wire(context, event_type, inputs, outputs). dataset tự thêm facet version khi ref.version có giá trị.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch5 s45–s58, Ch7 s75–s77 và s96.
    """
    if event_type not in {"START", "COMPLETE", "FAIL"}:
        raise ValueError("Loại sự kiện lineage chưa được hỗ trợ")
    sources = [dataset(ref) for ref in sorted(inputs)]
    targets = (
        [dataset(ref, column_lineage_facet(ref, column_edges)) for ref in sorted(outputs)]
        if event_type == "COMPLETE"
        else []
    )
    return to_wire(context, event_type, sources, targets)


def trace_impact(events: list[dict], origin: ColumnRef, run_ids: set[str],
                 expected_edges: set[ColumnEdge]) -> ImpactResult:
    """Nhận RunEvent, cột gốc, tập runId của lô và tập cạnh kỳ vọng.
    Trả ImpactResult(coverage, observed_edges, impacts, paths):
    coverage là chuỗi "n/m"; observed_edges là danh sách ColumnEdge không trùng, đã sắp xếp;
    impacts là {"serving.orders_agent/order_status": "CONFIRMED_IMPACT" hoặc "POSSIBLE_IMPACT"},
    khóa dạng "<dataset>/<field>", không gồm origin; paths cùng khóa, giá trị là list[ColumnRef].
    Hàm reachable ở trên đã cấp phần duyệt đồ thị.
    Bỏ run thiếu terminal thành công. Đồ thị có thể lặp cạnh hoặc có chu trình.
    Quan sát 2 trong 3 cạnh kỳ vọng cho độ phủ 2/3. Đường phụ thuộc cạnh thiếu chỉ có thể là POSSIBLE_IMPACT.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch5 s45–s58, Ch7 s75–s77 và s96.
    """
    by_run: dict[str, list[dict]] = defaultdict(list)
    for event in events:
        run_id = event.get("run", {}).get("runId")
        if run_id in run_ids:
            by_run[run_id].append(event)

    observed_set: set[ColumnEdge] = set()
    for run_events in by_run.values():
        if len(run_events) != 2:
            continue
        start_ev, comp_ev = run_events[0], run_events[1]
        if start_ev.get("eventType") != "START" or comp_ev.get("eventType") != "COMPLETE":
            continue
        if (start_ev.get("job", {}).get("namespace"), start_ev.get("job", {}).get("name")) != (
            comp_ev.get("job", {}).get("namespace"), comp_ev.get("job", {}).get("name")
        ):
            continue
        for out in comp_ev.get("outputs", []):
            target_ns = out["namespace"]
            target_name = out["name"]
            fields = out.get("facets", {}).get("columnLineage", {}).get("fields", {})
            for target_field, info in fields.items():
                target_ref = ColumnRef(target_ns, target_name, target_field)
                for inp in info.get("inputFields", []):
                    source_ref = ColumnRef(inp["namespace"], inp["name"], inp["field"])
                    observed_set.add(ColumnEdge(source_ref, target_ref))

    coverage = f"{len(observed_set & expected_edges)}/{len(expected_edges)}"
    confirmed = reachable(origin, observed_set)
    possible = reachable(origin, observed_set | expected_edges)
    impacts: dict[str, str] = {}
    paths: dict[str, list[ColumnRef]] = {}
    for node, path in possible.items():
        if node == origin:
            continue
        key = f"{node.name}/{node.field}"
        if node in confirmed:
            impacts[key] = "CONFIRMED_IMPACT"
            paths[key] = confirmed[node]
        else:
            impacts[key] = "POSSIBLE_IMPACT"
            paths[key] = path
    return ImpactResult(
        coverage=coverage,
        observed_edges=sorted(observed_set),
        impacts=impacts,
        paths=paths,
    )
