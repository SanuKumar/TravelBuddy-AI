import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.flight_tool import search_flights

res = search_flights("Plan a 5 days trip to Paris from India")
print("res", res)
