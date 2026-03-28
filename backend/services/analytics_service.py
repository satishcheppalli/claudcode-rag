"""Analytics service backed by Azure Table Storage.

Tables used:
- raganalytics     — session activity per team
- ragfeedback      — thumbs-up / thumbs-down feedback
- ragauditlog      — admin audit trail
- ragtopsearches   — normalised search queries with counts & trending info
"""

from __future__ import annotations

import re
import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Any

import structlog
from azure.data.tables import TableClient

from backend.exceptions import (
    AnalyticsException,
    QueryNormalisationException,
    TopSearchesException,
)
from backend.models import (
    AuditEntry,
    FeedbackEntry,
    TeamStats,
    TopQuestion,
    TopSearch,
    TopSearchGroup,
)

logger = structlog.get_logger(__name__)

# ── Constants ────────────────────────────────────────────────────────────────

_MAX_QUERY_LENGTH = 200

_SENSITIVE_KEYWORDS: set[str] = {
    "password",
    "ssn",
    "passport",
    "national id",
    "bank account",
    "credit card",
}

_EMAIL_PATTERN = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")
_PHONE_PATTERN = re.compile(
    r"(?:\+?\d{1,3}[\s\-]?)?\(?\d{3}\)?[\s\-]?\d{3}[\s\-]?\d{4}"
)
_NUMERIC_SEQUENCE_PATTERN = re.compile(r"\d{4,}")

# Punctuation to strip — keep hyphens and apostrophes
_PUNCTUATION_PATTERN = re.compile(r"[^\w\s\-']", re.UNICODE)
_WHITESPACE_COLLAPSE = re.compile(r"\s+")

# ── Topic groups ─────────────────────────────────────────────────────────────

TOPIC_GROUPS: dict[str, list[str]] = {
    "Policy & Benefits": [
        "leave", "holiday", "vacation", "medical", "expense",
        "allowance", "benefit", "insurance", "salary", "pay",
    ],
    "Process & Procedures": [
        "process", "procedure", "how to", "steps", "submit",
        "request", "approval", "workflow", "form", "apply",
    ],
    "Technical": [
        "system", "error", "login", "access", "install",
        "setup", "configure", "issue", "bug", "technical",
        "password reset",
    ],
    "People & HR": [
        "hire", "onboard", "employee", "team", "manager",
        "performance", "review", "training", "promotion",
    ],
    "Compliance & Legal": [
        "policy", "compliance", "legal", "regulation", "audit",
        "gdpr", "data", "privacy", "security",
    ],
}


# ── Free functions ───────────────────────────────────────────────────────────


def normalise_query(query: str) -> str:
    """Lowercase, strip punctuation (keep hyphens/apostrophes), collapse
    whitespace, and truncate to 200 characters.

    Raises ``QueryNormalisationException`` on failure.
    """
    try:
        text = query.lower()
        text = _PUNCTUATION_PATTERN.sub("", text)
        text = _WHITESPACE_COLLAPSE.sub(" ", text).strip()
        return text[:_MAX_QUERY_LENGTH]
    except Exception as exc:
        logger.error("query_normalisation_failed", query=query[:50], error=str(exc))
        raise QueryNormalisationException(
            f"Failed to normalise query: {exc}"
        ) from exc


def is_sensitive_query(query: str) -> bool:
    """Return ``True`` when *query* looks like it contains PII or secrets."""
    lower = query.lower()

    if _EMAIL_PATTERN.search(lower):
        return True
    if _PHONE_PATTERN.search(lower):
        return True
    if _NUMERIC_SEQUENCE_PATTERN.search(lower):
        return True
    for keyword in _SENSITIVE_KEYWORDS:
        if keyword in lower:
            return True
    return False


def infer_topic(query: str) -> str:
    """Return the best-matching topic for *query* using keyword overlap.

    Multi-word keywords (e.g. ``"how to"``, ``"password reset"``) are
    checked first so they can match even when individual words would match
    a different group.  Falls back to ``"General"``.
    """
    lower = query.lower()
    best_topic = "General"
    best_score = 0

    for topic, keywords in TOPIC_GROUPS.items():
        score = 0
        for kw in keywords:
            if kw in lower:
                score += 1
        if score > best_score:
            best_score = score
            best_topic = topic

    return best_topic


def _is_trending(
    count_last_24h: int,
    count_prior_24h: int,
    multiplier: float = 2.0,
    min_count: int = 3,
) -> bool:
    """Return ``True`` when a query is trending.

    Trending means: the count in the last 24 h exceeds the prior 24 h count
    multiplied by *multiplier* **and** the last-24h count meets *min_count*.
    """
    return (
        count_last_24h > count_prior_24h * multiplier
        and count_last_24h >= min_count
    )


# ── Service ──────────────────────────────────────────────────────────────────


class AnalyticsService:
    """High-level analytics operations backed by Azure Table Storage."""

    def __init__(self, table_service: Any, config: dict) -> None:
        """Initialise with an Azure ``TableServiceClient`` and app config.

        Expected config keys (with sensible defaults):
        - ``active_user_window_hours`` (int, default 72)
        - ``trending_multiplier`` (float, default 2.0)
        - ``trending_min_count`` (int, default 3)
        - ``suppression_down_ratio`` (float, default 0.6)
        - ``suppression_min_feedback`` (int, default 3)
        """
        self._config = config
        try:
            self._analytics_table: TableClient = (
                table_service.create_table_if_not_exists("raganalytics")
            )
            self._feedback_table: TableClient = (
                table_service.create_table_if_not_exists("ragfeedback")
            )
            self._audit_table: TableClient = (
                table_service.create_table_if_not_exists("ragauditlog")
            )
            self._top_searches_table: TableClient = (
                table_service.create_table_if_not_exists("ragtopsearches")
            )
            logger.info("analytics_service_initialised")
        except Exception as exc:
            logger.error("analytics_init_failed", error=str(exc), exc_info=True)
            raise AnalyticsException(
                f"Failed to initialise analytics tables: {exc}"
            ) from exc

    # ── helpers ───────────────────────────────────────────────────────────

    @property
    def _trending_multiplier(self) -> float:
        return float(self._config.get("trending_multiplier", 2.0))

    @property
    def _trending_min_count(self) -> int:
        return int(self._config.get("trending_min_count", 3))

    @property
    def _active_user_window_hours(self) -> int:
        return int(self._config.get("active_user_window_hours", 72))

    @property
    def _suppression_down_ratio(self) -> float:
        return float(self._config.get("suppression_down_ratio", 0.6))

    @property
    def _suppression_min_feedback(self) -> int:
        return int(self._config.get("suppression_min_feedback", 3))

    # ── Session activity ─────────────────────────────────────────────────

    def record_session_activity(
        self, team: str, session_id: str, user_name: str
    ) -> None:
        """Upsert a session-activity row into ``raganalytics``.

        PartitionKey = team, RowKey = session_id.  Each upsert bumps
        ``query_count`` and updates ``last_active``.
        """
        try:
            now = datetime.now(timezone.utc).isoformat()

            # Try to fetch existing entity
            existing: dict | None = None
            try:
                existing = self._analytics_table.get_entity(
                    partition_key=team, row_key=session_id
                )
            except Exception:
                pass  # entity does not exist yet

            query_count = 1
            if existing:
                query_count = int(existing.get("query_count", 0)) + 1

            entity: dict[str, Any] = {
                "PartitionKey": team,
                "RowKey": session_id,
                "user_name": user_name,
                "query_count": query_count,
                "last_active": now,
            }
            if not existing:
                entity["created_at"] = now

            self._analytics_table.upsert_entity(entity)
            logger.info(
                "session_activity_recorded",
                team=team,
                session_id=session_id,
                user_name=user_name,
                query_count=query_count,
            )
        except AnalyticsException:
            raise
        except Exception as exc:
            logger.error(
                "record_session_activity_failed",
                team=team,
                session_id=session_id,
                error=str(exc),
                exc_info=True,
            )
            raise AnalyticsException(
                f"Failed to record session activity: {exc}"
            ) from exc

    # ── Query search tracking ────────────────────────────────────────────

    def record_query_search(self, team: str, query: str) -> None:
        """Record a search query in ``ragtopsearches``.

        Performs normalisation, privacy filtering, topic inference, daily
        count rotation, and trending detection.
        """
        try:
            normalised = normalise_query(query)

            if not normalised:
                logger.debug("empty_normalised_query", team=team)
                return

            if is_sensitive_query(query):
                logger.info(
                    "sensitive_query_skipped", team=team, query_preview=normalised[:30]
                )
                return

            topic = infer_topic(normalised)
            now = datetime.now(timezone.utc)
            today = now.date()
            row_key = normalised  # use normalised query as RowKey for dedup

            # Try to fetch existing entity
            existing: dict | None = None
            try:
                existing = self._top_searches_table.get_entity(
                    partition_key=team, row_key=row_key
                )
            except Exception:
                pass  # not found

            count: int
            count_last_24h: int
            count_prior_24h: int

            if existing:
                count = int(existing.get("count", 0))
                count_last_24h = int(existing.get("count_last_24h", 0))
                count_prior_24h = int(existing.get("count_prior_24h", 0))

                # Daily rotation: if last_asked date differs from today,
                # shift counts
                last_asked_raw = existing.get("last_asked", "")
                if last_asked_raw:
                    try:
                        if isinstance(last_asked_raw, datetime):
                            last_asked_date = last_asked_raw.date()
                        else:
                            last_asked_date = datetime.fromisoformat(
                                str(last_asked_raw)
                            ).date()

                        if last_asked_date != today:
                            count_prior_24h = count_last_24h
                            count_last_24h = 0
                    except (ValueError, TypeError):
                        # Unable to parse — treat as new day
                        count_prior_24h = count_last_24h
                        count_last_24h = 0

                count += 1
                count_last_24h += 1
            else:
                count = 1
                count_last_24h = 1
                count_prior_24h = 0

            trending = _is_trending(
                count_last_24h,
                count_prior_24h,
                self._trending_multiplier,
                self._trending_min_count,
            )

            entity: dict[str, Any] = {
                "PartitionKey": team,
                "RowKey": row_key,
                "query": normalised,
                "normalised_query": normalised,
                "count": count,
                "count_last_24h": count_last_24h,
                "count_prior_24h": count_prior_24h,
                "is_trending": trending,
                "is_suppressed": bool(existing.get("is_suppressed", False))
                if existing
                else False,
                "topic_hint": topic,
                "last_asked": now.isoformat(),
            }
            if not existing:
                entity["first_asked"] = now.isoformat()
            else:
                entity["first_asked"] = existing.get(
                    "first_asked", now.isoformat()
                )

            self._top_searches_table.upsert_entity(entity)
            logger.info(
                "query_search_recorded",
                team=team,
                normalised_query=normalised[:40],
                count=count,
                trending=trending,
                topic=topic,
            )
        except (AnalyticsException, QueryNormalisationException):
            raise
        except Exception as exc:
            logger.error(
                "record_query_search_failed",
                team=team,
                error=str(exc),
                exc_info=True,
            )
            raise TopSearchesException(
                f"Failed to record query search: {exc}"
            ) from exc

    # ── Feedback ─────────────────────────────────────────────────────────

    def record_feedback(
        self,
        team: str,
        session_id: str,
        user_name: str,
        question: str,
        answer_excerpt: str,
        rating: str,
        comment: str | None,
    ) -> None:
        """Insert a feedback row into ``ragfeedback``."""
        try:
            row_key = str(uuid.uuid4())
            now = datetime.now(timezone.utc).isoformat()

            entity: dict[str, Any] = {
                "PartitionKey": team,
                "RowKey": row_key,
                "session_id": session_id,
                "user_name": user_name,
                "question": question,
                "answer_excerpt": answer_excerpt[:500] if answer_excerpt else "",
                "rating": rating,
                "comment": comment or "",
                "created_at": now,
            }
            self._feedback_table.create_entity(entity)
            logger.info(
                "feedback_recorded",
                team=team,
                session_id=session_id,
                rating=rating,
                row_key=row_key,
            )
        except AnalyticsException:
            raise
        except Exception as exc:
            logger.error(
                "record_feedback_failed",
                team=team,
                session_id=session_id,
                error=str(exc),
                exc_info=True,
            )
            raise AnalyticsException(
                f"Failed to record feedback: {exc}"
            ) from exc

    # ── Suppression ──────────────────────────────────────────────────────

    def update_suppression(self, team: str, normalised_query: str) -> None:
        """Check the feedback ratio for *normalised_query* and update
        ``is_suppressed`` in ``ragtopsearches`` accordingly.

        A query is auto-suppressed when:
        - total feedback count >= ``suppression_min_feedback``
        - the proportion of ``"down"`` ratings >= ``suppression_down_ratio``
        """
        try:
            # Gather all feedback mentioning this query for the team
            feedback_entities = list(
                self._feedback_table.query_entities(
                    query_filter=f"PartitionKey eq '{team}'"
                )
            )

            # Filter feedback that matches the normalised query
            matching = [
                f
                for f in feedback_entities
                if normalise_query(f.get("question", "")) == normalised_query
            ]

            total = len(matching)
            if total < self._suppression_min_feedback:
                return

            down_count = sum(
                1 for f in matching if f.get("rating", "").lower() == "down"
            )
            ratio = down_count / total if total > 0 else 0.0

            should_suppress = ratio >= self._suppression_down_ratio

            # Update the top-searches entity
            try:
                existing = self._top_searches_table.get_entity(
                    partition_key=team, row_key=normalised_query
                )
                existing["is_suppressed"] = should_suppress
                self._top_searches_table.upsert_entity(dict(existing))
                logger.info(
                    "suppression_updated",
                    team=team,
                    normalised_query=normalised_query[:40],
                    suppressed=should_suppress,
                    ratio=round(ratio, 3),
                    total_feedback=total,
                )
            except Exception:
                logger.debug(
                    "suppression_entity_not_found",
                    team=team,
                    normalised_query=normalised_query[:40],
                )
        except AnalyticsException:
            raise
        except Exception as exc:
            logger.error(
                "update_suppression_failed",
                team=team,
                normalised_query=normalised_query[:40],
                error=str(exc),
                exc_info=True,
            )
            raise AnalyticsException(
                f"Failed to update suppression: {exc}"
            ) from exc

    # ── Team stats ───────────────────────────────────────────────────────

    def get_team_stats(self, team: str) -> TeamStats:
        """Return aggregate statistics for *team*.

        ``active_users`` counts distinct ``user_name`` values whose
        ``last_active`` falls within the configured window.
        ``total_queries`` sums ``query_count`` across all sessions.
        Document counts come from the ``raganalytics`` entity with
        RowKey ``__team_meta__`` (if present).
        """
        try:
            entities = list(
                self._analytics_table.query_entities(
                    query_filter=f"PartitionKey eq '{team}'"
                )
            )

            cutoff = datetime.now(timezone.utc) - timedelta(
                hours=self._active_user_window_hours
            )
            active_users: set[str] = set()
            total_queries = 0

            total_documents = 0
            total_chunks = 0
            total_size = 0

            for entity in entities:
                row_key = entity.get("RowKey", "")

                # Check for meta row
                if row_key == "__team_meta__":
                    total_documents = int(entity.get("total_documents", 0))
                    total_chunks = int(entity.get("total_chunks", 0))
                    total_size = int(entity.get("total_size", 0))
                    continue

                total_queries += int(entity.get("query_count", 0))

                last_active_raw = entity.get("last_active", "")
                user_name = entity.get("user_name", "")
                if last_active_raw and user_name:
                    try:
                        if isinstance(last_active_raw, datetime):
                            last_active_dt = last_active_raw
                        else:
                            last_active_dt = datetime.fromisoformat(
                                str(last_active_raw)
                            )
                        if last_active_dt.tzinfo is None:
                            last_active_dt = last_active_dt.replace(
                                tzinfo=timezone.utc
                            )
                        if last_active_dt >= cutoff:
                            active_users.add(user_name)
                    except (ValueError, TypeError):
                        pass

            return TeamStats(
                total_documents=total_documents,
                total_chunks=total_chunks,
                total_size=total_size,
                active_users=len(active_users),
                total_queries=total_queries,
            )
        except AnalyticsException:
            raise
        except Exception as exc:
            logger.error(
                "get_team_stats_failed",
                team=team,
                error=str(exc),
                exc_info=True,
            )
            raise AnalyticsException(
                f"Failed to get team stats: {exc}"
            ) from exc

    # ── Top searches ─────────────────────────────────────────────────────

    def get_top_searches(
        self, team: str, limit: int = 20
    ) -> list[TopSearchGroup]:
        """Return top searches for *team* grouped by topic, excluding
        suppressed entries, sorted by count descending within each group.
        """
        try:
            entities = list(
                self._top_searches_table.query_entities(
                    query_filter=f"PartitionKey eq '{team}'"
                )
            )

            # Filter out suppressed
            non_suppressed = [
                e for e in entities if not e.get("is_suppressed", False)
            ]

            # Sort by count descending and take top N
            non_suppressed.sort(
                key=lambda e: int(e.get("count", 0)), reverse=True
            )
            top_entries = non_suppressed[:limit]

            # Group by topic
            groups_map: dict[str, list[TopSearch]] = defaultdict(list)
            for entity in top_entries:
                count_last_24h = int(entity.get("count_last_24h", 0))
                count_prior_24h = int(entity.get("count_prior_24h", 0))
                trending = _is_trending(
                    count_last_24h,
                    count_prior_24h,
                    self._trending_multiplier,
                    self._trending_min_count,
                )
                topic = entity.get("topic_hint", "General")
                ts = TopSearch(
                    query=entity.get("query", entity.get("normalised_query", "")),
                    normalised_query=entity.get("normalised_query", ""),
                    count=int(entity.get("count", 0)),
                    is_trending=trending,
                    is_suppressed=False,
                    topic=topic,
                )
                groups_map[topic].append(ts)

            # Build TopSearchGroup list, ordered by total count of group
            groups: list[TopSearchGroup] = []
            for topic in sorted(
                groups_map,
                key=lambda t: sum(s.count for s in groups_map[t]),
                reverse=True,
            ):
                groups.append(
                    TopSearchGroup(topic=topic, searches=groups_map[topic])
                )

            return groups
        except AnalyticsException:
            raise
        except Exception as exc:
            logger.error(
                "get_top_searches_failed",
                team=team,
                error=str(exc),
                exc_info=True,
            )
            raise TopSearchesException(
                f"Failed to get top searches: {exc}"
            ) from exc

    def get_global_top_searches(self, limit: int = 50) -> list[dict]:
        """Return top searches across all teams combined.

        Each entry includes a ``team`` field.  Results are sorted by
        count descending.
        """
        try:
            # Query all entities (no partition filter)
            entities = list(
                self._top_searches_table.query_entities(query_filter="")
            )

            # Filter suppressed
            non_suppressed = [
                e for e in entities if not e.get("is_suppressed", False)
            ]

            non_suppressed.sort(
                key=lambda e: int(e.get("count", 0)), reverse=True
            )
            top_entries = non_suppressed[:limit]

            results: list[dict] = []
            for entity in top_entries:
                count_last_24h = int(entity.get("count_last_24h", 0))
                count_prior_24h = int(entity.get("count_prior_24h", 0))
                trending = _is_trending(
                    count_last_24h,
                    count_prior_24h,
                    self._trending_multiplier,
                    self._trending_min_count,
                )
                results.append(
                    {
                        "query": entity.get(
                            "query", entity.get("normalised_query", "")
                        ),
                        "normalised_query": entity.get("normalised_query", ""),
                        "count": int(entity.get("count", 0)),
                        "is_trending": trending,
                        "topic": entity.get("topic_hint", "General"),
                        "team": entity.get("PartitionKey", ""),
                        "last_asked": entity.get("last_asked", ""),
                    }
                )

            return results
        except AnalyticsException:
            raise
        except Exception as exc:
            logger.error(
                "get_global_top_searches_failed",
                error=str(exc),
                exc_info=True,
            )
            raise TopSearchesException(
                f"Failed to get global top searches: {exc}"
            ) from exc

    # ── Top questions ────────────────────────────────────────────────────

    def get_top_questions(
        self, team: str, days: int = 7, limit: int = 20
    ) -> list[dict]:
        """Return top questions asked within the last *days* days.

        Questions are extracted from feedback entries for the team,
        grouped by normalised question text, and sorted by count.
        """
        try:
            entities = list(
                self._feedback_table.query_entities(
                    query_filter=f"PartitionKey eq '{team}'"
                )
            )

            cutoff = datetime.now(timezone.utc) - timedelta(days=days)
            question_counts: dict[str, dict[str, Any]] = {}

            for entity in entities:
                created_raw = entity.get("created_at", "")
                if created_raw:
                    try:
                        if isinstance(created_raw, datetime):
                            created_dt = created_raw
                        else:
                            created_dt = datetime.fromisoformat(str(created_raw))
                        if created_dt.tzinfo is None:
                            created_dt = created_dt.replace(tzinfo=timezone.utc)
                        if created_dt < cutoff:
                            continue
                    except (ValueError, TypeError):
                        continue
                else:
                    continue

                question = entity.get("question", "").strip()
                if not question:
                    continue

                normalised = normalise_query(question)
                if normalised in question_counts:
                    question_counts[normalised]["count"] += 1
                    # Keep the latest timestamp
                    if created_raw > question_counts[normalised]["last_asked"]:
                        question_counts[normalised]["last_asked"] = created_raw
                        question_counts[normalised]["question"] = question
                else:
                    question_counts[normalised] = {
                        "question": question,
                        "count": 1,
                        "last_asked": created_raw
                        if isinstance(created_raw, str)
                        else created_raw.isoformat(),
                    }

            # Sort and limit
            sorted_questions = sorted(
                question_counts.values(),
                key=lambda q: q["count"],
                reverse=True,
            )[:limit]

            return [
                {
                    "question": q["question"],
                    "count": q["count"],
                    "last_asked": q["last_asked"],
                }
                for q in sorted_questions
            ]
        except AnalyticsException:
            raise
        except Exception as exc:
            logger.error(
                "get_top_questions_failed",
                team=team,
                error=str(exc),
                exc_info=True,
            )
            raise AnalyticsException(
                f"Failed to get top questions: {exc}"
            ) from exc

    # ── Manual suppression toggle ────────────────────────────────────────

    def suppress_query(
        self, team: str, normalised_query: str, suppress: bool
    ) -> None:
        """Manually suppress or unsuppress a query in ``ragtopsearches``."""
        try:
            existing = self._top_searches_table.get_entity(
                partition_key=team, row_key=normalised_query
            )
            existing["is_suppressed"] = suppress
            self._top_searches_table.upsert_entity(dict(existing))
            logger.info(
                "query_suppression_toggled",
                team=team,
                normalised_query=normalised_query[:40],
                suppressed=suppress,
            )
        except AnalyticsException:
            raise
        except Exception as exc:
            logger.error(
                "suppress_query_failed",
                team=team,
                normalised_query=normalised_query[:40],
                error=str(exc),
                exc_info=True,
            )
            raise TopSearchesException(
                f"Failed to suppress query: {exc}"
            ) from exc

    # ── Audit log ────────────────────────────────────────────────────────

    def record_audit(
        self,
        session_id: str,
        action: str,
        target_team: str,
        detail: str,
        ip_address: str,
        success: bool = True,
    ) -> None:
        """Insert an audit-log entry into ``ragauditlog``.

        PartitionKey = ``"audit"`` (single partition for simple retrieval).
        RowKey = inverse-tick UUID for reverse-chronological ordering.
        """
        try:
            # Inverse tick for reverse-chronological sort in Table Storage
            now = datetime.now(timezone.utc)
            max_ticks = 2534023007999999999  # datetime.max ticks approx
            now_ticks = int(now.timestamp() * 10_000_000)
            inverse_tick = str(max_ticks - now_ticks)
            row_key = f"{inverse_tick}_{uuid.uuid4()}"

            entity: dict[str, Any] = {
                "PartitionKey": "audit",
                "RowKey": row_key,
                "session_id": session_id,
                "action": action,
                "target_team": target_team,
                "detail": detail[:2000] if detail else "",
                "ip_address": ip_address or "",
                "performed_at": now.isoformat(),
                "success": success,
            }
            self._audit_table.create_entity(entity)
            logger.info(
                "audit_recorded",
                action=action,
                target_team=target_team,
                success=success,
            )
        except AnalyticsException:
            raise
        except Exception as exc:
            logger.error(
                "record_audit_failed",
                action=action,
                target_team=target_team,
                error=str(exc),
                exc_info=True,
            )
            raise AnalyticsException(
                f"Failed to record audit entry: {exc}"
            ) from exc

    def get_audit_log(
        self, limit: int = 100, offset: int = 0
    ) -> tuple[list[AuditEntry], int]:
        """Return paginated audit log entries (newest first) and total count.

        Because RowKeys use inverse ticks, the natural Table Storage sort
        order is already reverse-chronological.
        """
        try:
            entities = list(
                self._audit_table.query_entities(
                    query_filter="PartitionKey eq 'audit'"
                )
            )

            # Already sorted by RowKey (inverse tick = newest first)
            total = len(entities)
            page = entities[offset : offset + limit]

            entries: list[AuditEntry] = []
            for entity in page:
                entries.append(
                    AuditEntry(
                        id=entity.get("RowKey", ""),
                        action=entity.get("action", ""),
                        target_team=entity.get("target_team", ""),
                        detail=entity.get("detail", ""),
                        performed_at=entity.get("performed_at", ""),
                        ip_address=entity.get("ip_address", ""),
                        success=bool(entity.get("success", True)),
                    )
                )

            return entries, total
        except AnalyticsException:
            raise
        except Exception as exc:
            logger.error(
                "get_audit_log_failed",
                error=str(exc),
                exc_info=True,
            )
            raise AnalyticsException(
                f"Failed to get audit log: {exc}"
            ) from exc

    # ── Feedback retrieval ───────────────────────────────────────────────

    def get_feedback(
        self, team: str, limit: int = 50, offset: int = 0
    ) -> tuple[list[FeedbackEntry], int]:
        """Return paginated feedback entries for *team* (newest first)
        and the total count.
        """
        try:
            entities = list(
                self._feedback_table.query_entities(
                    query_filter=f"PartitionKey eq '{team}'"
                )
            )

            # Sort by created_at descending
            def _sort_key(e: dict) -> str:
                raw = e.get("created_at", "")
                if isinstance(raw, datetime):
                    return raw.isoformat()
                return str(raw)

            entities.sort(key=_sort_key, reverse=True)

            total = len(entities)
            page = entities[offset : offset + limit]

            entries: list[FeedbackEntry] = []
            for entity in page:
                created_raw = entity.get("created_at", "")
                if isinstance(created_raw, datetime):
                    created_str = created_raw.isoformat()
                else:
                    created_str = str(created_raw)

                entries.append(
                    FeedbackEntry(
                        id=entity.get("RowKey", ""),
                        session_id=entity.get("session_id", ""),
                        user_name=entity.get("user_name", ""),
                        question=entity.get("question", ""),
                        answer_excerpt=entity.get("answer_excerpt", ""),
                        rating=entity.get("rating", ""),
                        comment=entity.get("comment") or None,
                        created_at=created_str,
                        team=team,
                    )
                )

            return entries, total
        except AnalyticsException:
            raise
        except Exception as exc:
            logger.error(
                "get_feedback_failed",
                team=team,
                error=str(exc),
                exc_info=True,
            )
            raise AnalyticsException(
                f"Failed to get feedback: {exc}"
            ) from exc
