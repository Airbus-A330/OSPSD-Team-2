# Kickoff Handoff launch-week evidence

The reporting window is December 2 at 00:00 through December 7 at 00:00 UTC, with an exclusive end. The two captures have different coverage. The CSV and JSON retain only aggregate counts and source metadata.

| Capture | Coverage | Reproduce or interpret |
| --- | --- | --- |
| [Calendar requests by UTC day, operation, status, and release](calendar-requests.csv) | Full reporting window. The six panels refreshed after the window closed. The request log supplied the counts. | Use the same absolute window in the [public dashboard](https://gianthamster2577.grafana.net/public-dashboards/94e9aa89613d4e1faea770e897d47f37?from=1796169600000&to=1796601600000&timezone=utc). Count distinct request IDs in **Request outcomes with release request ID and trace ID**, then group by UTC date, release, operation, HTTP status, and outcome. December 4 and 5 produced no rows. Sum `request_count` to reproduce the report. |
| [Product Usage snapshot](product-usage-snapshot.json) | The 14-day Usage view through December 6 at 20:55:37 UTC. | Compare the counts with the [signed-in Usage page](https://ospsd-team-2-5ogi.onrender.com/usage) and the [metric definitions](../extra-credit/usage-statistics.md). The snapshot preserves what the page showed at capture time. Current Usage cards respond to a rolling window. |

To reproduce the Calendar classification, order records by timestamp and start a new sequence after a gap longer than 60 seconds. The 12 matching sequences each contained Create 201, Get 200, Replace 200, Get 200, Delete 204, Get 404, Delete 404, Delete 404, and Get 404, in that order. The final four outcomes match the [Calendar smoke and cleanup procedure](../../../scripts/smoke_calendar.py). An isolated Create 401 remains unclassified. Sequence matching provides an inference about the traffic source. The log has no test or user labels.

The Usage view showed one conversation on December 3 and three on December 6. The app creates the first accepted request and its conversation in the same transaction with the same timestamp. Four such starts account for all four requests in the captured 14-day view. A five-minute active count describes only activity around capture time. It supplies no launch-week unique-user denominator. [Run store](../../../agent_service/store.py)
