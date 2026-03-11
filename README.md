\## Results



\### Runtime Status

\- MySQL server: running on `127.0.0.1:3306`

\- Flask API: running on `127.0.0.1:5000`



\### API Validation (from `submission\_evidence`)

\- `01\_home.txt` → `HTTP/1.1 200 OK`

\- `02\_health.txt` → `HTTP/1.1 200 OK`

\- `03\_products.txt` → `HTTP/1.1 200 OK`

\- `04\_orders.txt` → `HTTP/1.1 200 OK`

\- `05\_events.txt` → `HTTP/1.1 200 OK`

\- `06\_post\_event.txt` → `HTTP/1.1 201 CREATED`

\- `07\_post\_order.txt` → `HTTP/1.1 201 CREATED`

\- `08\_orders\_after\_post.txt` → `HTTP/1.1 200 OK`

\- `09\_events\_after\_post.txt` → `HTTP/1.1 200 OK`



\### Notes

\- `00\_final\_status.txt` is a manual summary file, so it correctly appears as `NO\_HTTP\_LINE` in regex-based HTTP scans.

\- Endpoints `/api/products`, `/api/orders`, and `/api/events` are now healthy and returning expected status codes.



