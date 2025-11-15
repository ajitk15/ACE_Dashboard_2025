# Configure the endpoints for each product area. Replace the placeholder URLs
# with your real health/metrics/ready endpoints. Multiple endpoints per section
# are supported.

TIMEOUT_SECONDS = 5


# Updated: use dictionary per service with {friendly_name: url}
SERVICES = {
    "snaplogic": {
        "SnapLogic1": "http://127.0.0.1:8000/ace/health?host=ajitk15&port=4415",
        "SnapLogic2": "http://ajitk15:7800/sanplogic1",
        "SnapLogic3": "http://ajitk15:7800/sanplogic1"
    },
    "ace": {
        "Node1": "http://127.0.0.1:8000/ace/health?host=ajitk15&port=4415",
        "Node2": "https://httpstat.us/200"
    },
    "redis": {
        "Primary Node": "https://httpstat.us/200",
        "Replica Node": "https://httpstat.us/404"
    },
    "redis1": {
        "Primary Node": "https://httpstat.us/200",
        "Replica Node": "https://httpstat.us/404"
    }
}
