-- One row per issue, with the span of consecutive observed open states.
-- Conflicting states at the same collection time break the open streak.
WITH observations AS (
    SELECT repository, issue_id, ingested_at,
           CASE WHEN count(DISTINCT state) = 1 THEN min(state) ELSE 'ambiguous' END AS state
    FROM issue_snapshots
    GROUP BY repository, issue_id, ingested_at
), history AS (
    SELECT *,
           max(ingested_at) FILTER (WHERE state <> 'open') OVER issue_history AS last_non_open,
           max(ingested_at) OVER issue_history AS last_observed
    FROM observations
    WINDOW issue_history AS (PARTITION BY repository, issue_id)
)
SELECT repository, issue_id, min(ingested_at) AS open_observed_since_utc,
       max(last_observed) AS last_observed_utc, count(*) AS open_observations,
       date_diff('second', min(ingested_at), max(last_observed)) / 3600.0 AS observed_span_hours
FROM history
WHERE state = 'open' AND (last_non_open IS NULL OR ingested_at > last_non_open)
GROUP BY repository, issue_id
HAVING count(*) >= 2
ORDER BY observed_span_hours DESC, repository, issue_id;

-- Creation-month counts for distinct issues actually seen in the stored runs.
-- Compare complete creation windows separately to infer changes in observed volume.
SELECT repository, date_trunc('month', created_at) AS created_month_utc,
       count(DISTINCT issue_id) AS observed_issues
FROM issue_snapshots
GROUP BY repository, created_month_utc
ORDER BY repository, created_month_utc;
