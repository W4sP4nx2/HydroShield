# ADR-022: keep agent records in SQL and scenario search in Qdrant

Status: accepted for the demo, 16 December 2026

## Decision

Agent records go in SQL: SQLite by default, Postgres when `DATABASE_URL` is set. Scenario search stays in Qdrant, in memory. We don't add pgvector.

| Need | Store | Why |
| --- | --- | --- |
| Receipts, handoffs, cards, alerts, runs and labels | SQLite or Postgres | They need transactions, dates, exports and a check for changed rows. They are never searched by meaning |
| Demo scenarios and policies | Qdrant in memory, 23 passages | Read-only, rebuilt from a file in the repository, and no server to run |

The two stores share no data, so nothing has to be kept in sync. No agent can edit a record.

## Why not pgvector now

pgvector's main advantage is searching vectors next to relational rows in one transaction. HydroShield doesn't do that. The scenarios use keyword vectors, with no embedding model. At 23 passages, the speed differences reported for millions of vectors don't apply. We haven't measured either engine at that size.

## When to look again

- **Use pgvector** if a utility already runs Postgres and wants its approved procedures in the same database and backup.
- **Use a Qdrant server** if there are several utilities, or if search must filter by permission across millions of passages.

Either way, a search must filter by utility before it ranks, and a test must show that one utility can't see another's text.

See [records, memory and packages](ML_DEPLOYMENT.md#records-memory-and-packages) for the log, caches and memory use.
