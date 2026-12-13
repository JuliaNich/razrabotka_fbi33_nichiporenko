#!/bin/bash
# использование: ./count_sql.sh CANCELLED | READY | ALL
STATUS=$1
if [ "$STATUS" = "ALL" ]; then VARS='{}'; else VARS="{\"status\":\"$STATUS\"}"; fi
PATTERN="Engine (SELECT|INSERT|UPDATE|DELETE)"
BEFORE=$(grep -cE "$PATTERN" server.log)
curl -s -X POST http://localhost:8000/graphql \
  -H "Content-Type: application/json" \
  -d "{\"query\":\"query A(\$status: OrderStatus) { orders(status: \$status) 
  { id status total customerName restaurant { name } items { quantity price dish { name } } } }\",\"variables\":$VARS}" > /tmp/out.json
sleep 1
AFTER=$(grep -cE "$PATTERN" server.log)
echo "Заказов в ответе: $(python -c "import json;print(len(json.load(open('/tmp/out.json'))['data']['orders']))")"
echo "SQL-запросов: $((AFTER-BEFORE))"
