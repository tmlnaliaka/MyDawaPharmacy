# Performance / Load Testing

## Locust
```bash
cd backend
pip install locust
locust -f tests/performance/locustfile.py --host=http://localhost:8000
```
Then open http://localhost:8089
- Set users: 100
- Spawn rate: 10

## JMeter (optional)
- Use JMeter 5.6+
- Thread Group: 50 users, ramp-up 30s, loop count 10
- Samplers: GET /api/v1/products/, POST /api/v1/auth/login
- Listeners: Summary Report, Aggregate Report
