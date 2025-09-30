#!/bin/bash

# Clean up any existing containers
docker stop arxiv-server 2>/dev/null || true
docker rm arxiv-server 2>/dev/null || true

echo "Starting test server on port 8081..."
docker run -d --name arxiv-server -p 8081:8080 arxiv-server:latest > /dev/null

# Wait for startup
echo "Waiting for server startup..."
sleep 5

# Test endpoints
echo "Testing /papers endpoint..."
RESPONSE=$(curl -s -w "%{http_code}" http://localhost:8081/papers)
HTTP_CODE="${RESPONSE: -3}"
BODY="${RESPONSE%???}"
if [ "$HTTP_CODE" = "200" ] && echo "$BODY" | grep -q '"arxiv_id"' && echo "$BODY" | grep -q '"title"' && echo "$BODY" | grep -q '"authors"' && echo "$BODY" | grep -q '"categories"'; then
    echo "✓ /papers endpoint working"
else
    echo "✗ /papers endpoint failed (HTTP: $HTTP_CODE)"
fi

echo "Testing /stats endpoint..."
RESPONSE=$(curl -s -w "%{http_code}" http://localhost:8081/stats)
HTTP_CODE="${RESPONSE: -3}"
BODY="${RESPONSE%???}"
if [ "$HTTP_CODE" = "200" ] && echo "$BODY" | grep -q '"total_papers"' && echo "$BODY" | grep -q '"total_words"' && echo "$BODY" | grep -q '"unique_words"' && echo "$BODY" | grep -q '"top_10_words"' && echo "$BODY" | grep -q '"category_distribution"'; then
    echo "✓ /stats endpoint working"
else
    echo "✗ /stats endpoint failed (HTTP: $HTTP_CODE)"
fi

echo "Testing search endpoint..."
RESPONSE=$(curl -s -w "%{http_code}" "http://localhost:8081/search?q=machine")
HTTP_CODE="${RESPONSE: -3}"
BODY="${RESPONSE%???}"
if [ "$HTTP_CODE" = "200" ] && echo "$BODY" | grep -q '"query"' && echo "$BODY" | grep -q '"results"'; then
    echo "✓ /search endpoint working"
else
    echo "✗ /search endpoint failed (HTTP: $HTTP_CODE)"
fi

echo "Testing 404 handling..."
HTTP_CODE=$(curl -s -o /dev/null -w "%{http_code}" http://localhost:8081/invalid)
if [ "$HTTP_CODE" = "404" ]; then
    echo "✓ 404 handling working"
else
    echo "✗ 404 handling failed (got $HTTP_CODE)"
fi

# Cleanup
echo "Cleaning up..."
docker stop arxiv-server 2>/dev/null || true
docker rm arxiv-server 2>/dev/null || true
echo "Tests complete"