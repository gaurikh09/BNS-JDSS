"""
ai.evaluation.retrieval_eval
─────────────────────────────
Retrieval evaluation metrics for the BNS-JDSS legal knowledge base.

Measures:
  - Recall@k    : fraction of relevant sources found in top-k results
  - Precision@k : fraction of top-k results that are relevant
  - MRR         : Mean Reciprocal Rank (1/rank of first relevant result)
  - Citation correctness : whether retrieved sections match expected
  - Coverage    : fraction of benchmark queries that returned any results

Usage
-----
    from ai.evaluation.retrieval_eval import evaluate_retrieval
    results = evaluate_retrieval(top_k=10)
    print(results.summary())

The evaluation uses RetrievalBenchmarkItem records from apps.datasets
as the ground truth. Only REVIEWED items are used as ground truth —
unreviewed items are excluded.

The retrieval itself uses the existing hybrid retriever (BM25 + FAISS)
from apps.retrieval.services, so the evaluation tests the same pipeline
the application uses.
"""

import logging
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set
from collections import defaultdict

logger = logging.getLogger(__name__)


# ── Result dataclasses ─────────────────────────────────────────────────

@dataclass
class QueryResult:
    """Evaluation result for a single benchmark query."""
    query_id:           str = ""
    user_query:          str = ""
    query_type:          str = ""
    relevant_ids:        Set[int] = field(default_factory=set)
    retrieved_ids:       List[int] = field(default_factory=list)
    retrieved_scores:   List[float] = field(default_factory=list)
    recall_at_1:         float = 0.0
    recall_at_3:         float = 0.0
    recall_at_5:         float = 0.0
    recall_at_10:        float = 0.0
    precision_at_1:      float = 0.0
    precision_at_3:      float = 0.0
    precision_at_5:      float = 0.0
    precision_at_10:     float = 0.0
    reciprocal_rank:     float = 0.0
    has_results:         bool = False
    citation_correct:    bool = False
    no_answer_correct:    bool = False  # True if query_type=NO_ANSWER_AVAILABLE and no relevant results


@dataclass
class EvaluationReport:
    """Aggregate evaluation report across all benchmark queries."""
    total_queries:       int = 0
    evaluated_queries:   int = 0
    mean_recall_at_1:    float = 0.0
    mean_recall_at_3:    float = 0.0
    mean_recall_at_5:    float = 0.0
    mean_recall_at_10:   float = 0.0
    mean_precision_at_1: float = 0.0
    mean_precision_at_3: float = 0.0
    mean_precision_at_5: float = 0.0
    mean_precision_at_10:float = 0.0
    mean_reciprocal_rank:float = 0.0
    coverage:            float = 0.0  # fraction of queries returning any results
    citation_correct_rate: float = 0.0
    no_answer_rate:       float = 0.0  # correctly returning no answer for NO_ANSWER queries
    per_query:            List[QueryResult] = field(default_factory=list)
    by_type:              Dict[str, Dict[str, float]] = field(default_factory=dict)

    def summary(self) -> str:
        lines = [
            "Retrieval Evaluation Report",
            "=" * 50,
            f"  Total queries    : {self.total_queries}",
            f"  Evaluated        : {self.evaluated_queries}",
            f"  Coverage         : {self.coverage:.3f}",
            f"  Mean Recall@1    : {self.mean_recall_at_1:.3f}",
            f"  Mean Recall@3    : {self.mean_recall_at_3:.3f}",
            f"  Mean Recall@5    : {self.mean_recall_at_5:.3f}",
            f"  Mean Recall@10   : {self.mean_recall_at_10:.3f}",
            f"  Mean Precision@1  : {self.mean_precision_at_1:.3f}",
            f"  Mean Precision@5  : {self.mean_precision_at_5:.3f}",
            f"  Mean MRR          : {self.mean_reciprocal_rank:.3f}",
            f"  Citation correct  : {self.citation_correct_rate:.3f}",
            f"  No-answer correct : {self.no_answer_rate:.3f}",
        ]
        if self.by_type:
            lines.append("\n  By query type:")
            for qtype, stats in sorted(self.by_type.items()):
                lines.append(f"    {qtype:25s}: Recall@5={stats.get('recall_at_5',0):.3f} MRR={stats.get('mrr',0):.3f}")
        return "\n".join(lines)


# ── Metric calculations ─────────────────────────────────────────────────

def _recall_at_k(relevant: Set[int], retrieved: List[int], k: int) -> float:
    """Recall@k = |relevant ∩ retrieved[:k]| / |relevant|"""
    if not relevant:
        return 0.0
    top_k = set(retrieved[:k])
    return len(relevant & top_k) / len(relevant)


def _precision_at_k(relevant: Set[int], retrieved: List[int], k: int) -> float:
    """Precision@k = |relevant ∩ retrieved[:k]| / k"""
    if k == 0:
        return 0.0
    top_k = set(retrieved[:k])
    return len(relevant & top_k) / k


def _reciprocal_rank(relevant: Set[int], retrieved: List[int]) -> float:
    """MRR component = 1/rank of first relevant result."""
    for i, rid in enumerate(retrieved, 1):
        if rid in relevant:
            return 1.0 / i
    return 0.0


# ── Main evaluation function ─────────────────────────────────────────────

def evaluate_retrieval(top_k: int = 10, use_reviewed_only: bool = True) -> EvaluationReport:
    """
    Run retrieval evaluation against the benchmark dataset.

    Parameters
    ----------
    top_k : int
        Maximum number of results to retrieve per query.
    use_reviewed_only : bool
        If True, only use REVIEWED benchmark items as ground truth.

    Returns
    -------
    EvaluationReport
    """
    report = EvaluationReport()

    try:
        from apps.datasets.models import RetrievalBenchmarkItem, ReviewerStatus
        from apps.legal_sources.models import Section
        from apps.retrieval.services import run_hybrid_search
        from ai.llm.base_adapter import reset_adapter_cache
        reset_adapter_cache()
    except ImportError:
        logger.error("Required modules not available for retrieval evaluation.")
        return report

    # Load benchmark items
    qs = RetrievalBenchmarkItem.objects.all()
    if use_reviewed_only:
        qs = qs.filter(reviewer_status=ReviewerStatus.REVIEWED)

    items = list(qs)
    report.total_queries = len(items)

    if not items:
        logger.warning("No benchmark items found for evaluation.")
        return report

    # Load all sections for retrieval
    all_sections = list(Section.objects.select_related("act"))
    if not all_sections:
        logger.warning("No sections in legal KB — cannot evaluate retrieval.")
        return report

    # Evaluate each query
    type_stats: Dict[str, List[QueryResult]] = defaultdict(list)

    for item in items:
        relevant_ids = set(item.relevant_source_ids or [])
        is_no_answer = item.query_type == "NO_ANSWER_AVAILABLE"

        # Run retrieval
        try:
            results = run_hybrid_search(item.user_query, all_sections, top_k=top_k)
        except Exception as exc:
            logger.warning("Retrieval failed for %s: %s", item.query_id, exc)
            results = []

        retrieved_ids = [r.get("object_id") for r in results if r.get("object_id")]

        # Calculate metrics
        qr = QueryResult(
            query_id       = item.query_id,
            user_query     = item.user_query,
            query_type     = item.query_type,
            relevant_ids   = relevant_ids,
            retrieved_ids  = retrieved_ids,
            retrieved_scores= [r.get("combined_score", 0.0) for r in results],
            has_results    = len(results) > 0,
            recall_at_1    = _recall_at_k(relevant_ids, retrieved_ids, 1),
            recall_at_3    = _recall_at_k(relevant_ids, retrieved_ids, 3),
            recall_at_5    = _recall_at_k(relevant_ids, retrieved_ids, 5),
            recall_at_10   = _recall_at_k(relevant_ids, retrieved_ids, 10),
            precision_at_1 = _precision_at_k(relevant_ids, retrieved_ids, 1),
            precision_at_3 = _precision_at_k(relevant_ids, retrieved_ids, 3),
            precision_at_5 = _precision_at_k(relevant_ids, retrieved_ids, 5),
            precision_at_10= _precision_at_k(relevant_ids, retrieved_ids, 10),
            reciprocal_rank= _reciprocal_rank(relevant_ids, retrieved_ids),
        )

        # Citation correctness: at least one relevant source in top-5
        if relevant_ids:
            qr.citation_correct = bool(relevant_ids & set(retrieved_ids[:5]))

        # No-answer correctness: for NO_ANSWER queries, correct if no results or
        # none of the results are in relevant_ids (system correctly says "I don't know")
        if is_no_answer:
            if not results or not (set(retrieved_ids) & relevant_ids):
                qr.no_answer_correct = True

        report.per_query.append(qr)
        type_stats[item.query_type].append(qr)
        report.evaluated_queries += 1

    # Aggregate
    n = report.evaluated_queries
    if n > 0:
        report.mean_recall_at_1    = sum(q.recall_at_1    for q in report.per_query) / n
        report.mean_recall_at_3    = sum(q.recall_at_3    for q in report.per_query) / n
        report.mean_recall_at_5    = sum(q.recall_at_5    for q in report.per_query) / n
        report.mean_recall_at_10   = sum(q.recall_at_10   for q in report.per_query) / n
        report.mean_precision_at_1 = sum(q.precision_at_1 for q in report.per_query) / n
        report.mean_precision_at_3 = sum(q.precision_at_3 for q in report.per_query) / n
        report.mean_precision_at_5 = sum(q.precision_at_5 for q in report.per_query) / n
        report.mean_precision_at_10= sum(q.precision_at_10 for q in report.per_query) / n
        report.mean_reciprocal_rank= sum(q.reciprocal_rank for q in report.per_query) / n
        report.coverage             = sum(1 for q in report.per_query if q.has_results) / n

        # Citation correctness rate (only for queries with relevant IDs)
        cite_queries = [q for q in report.per_query if q.relevant_ids]
        if cite_queries:
            report.citation_correct_rate = sum(1 for q in cite_queries if q.citation_correct) / len(cite_queries)

        # No-answer rate
        no_answer_queries = [q for q in report.per_query if q.query_type == "NO_ANSWER_AVAILABLE"]
        if no_answer_queries:
            report.no_answer_rate = sum(1 for q in no_answer_queries if q.no_answer_correct) / len(no_answer_queries)

    # By type
    for qtype, queries in type_stats.items():
        m = len(queries)
        if m > 0:
            report.by_type[qtype] = {
                "count":       m,
                "recall_at_5":  sum(q.recall_at_5 for q in queries) / m,
                "precision_at_5": sum(q.precision_at_5 for q in queries) / m,
                "mrr":          sum(q.reciprocal_rank for q in queries) / m,
                "coverage":     sum(1 for q in queries if q.has_results) / m,
            }

    reset_adapter_cache()
    logger.info("Retrieval evaluation complete: %d queries evaluated.", n)
    return report
