#!/usr/bin/env python3
"""AgriCast - a 5-day farm weather advisor for the command line.

Turns the OpenWeatherMap forecast into daily farming advice (irrigate, spray, plant) so farmers can plan field work. Runs as an interactive CLI, as a one-shot command, or as a plain-text HTTP service behind a load balancer. 

"""

import argparse, json, os, re, socket, sys, time
import urllib.error, urllib.parse, urllib.request
from collections import Counter, defaultdictfrom
from http.server import BaseHTTPRequestHandler, HTTPServer

API_URL = "https://api.openweathermap.org/data/2.5/forecast"
CACHE, CACHE_TTL = {}, 600 
CITY_RE = re.compile(r"^[A-Za-z][A-Za-z \-'.,]{1,49}$")
SORTS = {"date": ("date", False), "rain": ("rain", True), "temp": ("tmax", True), "wind": ("wind", True)}
FILTERS = {"all": lambda d: True, "rainy": lambda d: d["rain"] >= 2,
           "dry": lambda d: d["rain"] < 2, "field": lambda d: d["advice"].startswith("Good")}

class AgriError(Exception):
    """An error with a message taht is safe to show the user."""

def load_env(path=os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")):
    """Read KEY=VALUE lines from .env so the API key never lives in the code."""
    if os.path.exists(path):
        for line in open(path):
            if "=" in line:
                key, value = line.lstrip().split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip('"'))

def fetch_forecast(city):
    """Fetch the forecast for a city, with input validation, caching and clear errors."""
    city = city.strip()
    if not CITY_RE.match(city):
        raise AgriError("Invalid city name. Use letters only, e.g. 'Kigali' or 'Musanze'.")
    key = os.environ.get("OWM_API_KEY")
    if not key:
        raise AgriError("OWM_API_KEY is missing. Add it to your .env file (see .env.example).")
    if city.lower() in CACHE and time.time() - CACHE[city.lower()][0] < CACHE_TTL:
        return CACHE[city.lower()][1]
    url = API_URL + "?" + urllib.parse.urlencode({"q": city, "units": "metric", "appid": key})
    
    try:
        with urllib.request.urlopen(url, timeout=10) as resp:
            data = json.load(resp)
    except urllib.error.HTTPError as e:
        raise AgriError({401: "The API key is invalid or not active yet.",
                         404: f"City '{city}' was not found.",
                         429: "Too many requests. Please wait a minute and try again."}
                         .get(e.code, f"Weather service error (HTTP {e.code}).")) from None
    except (urllib.error.URLError, socket.timeout):
        raise AgriError("Cannot reach the weather service. Check your internet connection.") from None 
    
    except json.JSONDecodeError:
        raise AgriError("The weather service sent an invalid response. Try again later.") from None
    CACHE[city.lower()] = (time.time(), data)
    return data

def advice(day):
    """Simple agronomy rules turning weather into an action for the day."""

    if day["rain"] >= 10: return "Heavy rain : skip irrigation, clear drainage"
    if day["rain"] >= 2: return "Rain expected: no irigation needed"
    if day["wind"] >= 8: return "Windy: do not spray pesticides"
    if day["tmax"] >= 32: return "Hot: irrigate early morning or evening"
    if day["hum"] >= 85: return "Humid: watch crops for fungal disease"
    return "Good day for planting and field work"

def summarize(data):
    """Group the 3-hour forecast slots into one summary per day."""
    days = defaultdict(list)
    for slot in data.get("list", []):
        days[slot["dt_txt"][:10]].append(slot)
        out = []
        for date, slots in days.get("list", []):
            days[slot["dt_txt"][:10]].append(slot)
            out = []
            for date, slots in days.items():
                d = {"date": date,
                     "tmin": min(s["main"]["temp_min"] for s in slots),
                     "tmax": max(s["main"]["temp_max"] for s in slots),
                     "rain": round(sum(s.get("rain", {}).get("3h",0) for s in slots), 1),
                     "hum" : round(sum(s["main"]["humidity"] for s in slots) / len(slots)),
                     "wind": max(s["wind"]["speed"] for s in slots),
                     "sky": Counter(s["weather"][0]["description"] for s in slots).most_common(1)[0][0]}
                d["advice"] = advice(d)
                out.append(d)
                return out
                        
                        
def report(city, sort="date", filt="all"):
    """Build the text table shown in the terminal and over HTTP."""
    data = fetch_forecast(city)
    rows = [d for d in summarize(data) if FILTERS[filt](d)]
    field, reverse = SORTS[sort]
    rows.sort(key=lambda d: d[field], reverse=reverse)
    place = f"{data['city']['name']}, {data['city'].get('country', '')}"
    lines = [f"\n AgriCast 5-day farm forecast for {place} (sort: {sort}, filter: {filt})",
                    " " + "-" * 104, 
                    f" {'Date':<11}{'Min':>6}{'Rain mm':>9}  {'Rain':<10}{'Hum%':>5}{'Wind':>6}  {'Sky':<17}Advice",
                        " " +"-" * 104] 
    for d in rows:
        bar = "#" * min(10, round(d["rain"]))
        lines.append(f" {d['date']:<11}{d['tmin']:>5.0f}C{d['tmax']:>5.0f}C{d['rain']:>9}  {bar:<10}"
                                      f"{d['hum']:>5}{d['wind']:>5.1f}  {d['sky'][:16]:<17}{d['advice']}")

    if not rows: 
        lines.append(" No days match this filter.")
    lines.append(f"\n Data: OpenWeatherMap (openweathermap.org) | served by {socket.gethostname()}\n")
    return "\n".join(lines)


def interactive():

    """Menu-driven mode: search acity, then sort and filter its forecast."""
    print("\n Welcome to AgriCast - weather advice for your farm. Type 'q' to quit.")
    city, sort, filt = None, "date", "all"
    while True:
         
        if not city:
            city= input("\n Enter your city or district (e.g. Kigali): ").strip()
            if city.lower() == "q": break
        try:
            print(report(city, sort, filt))
        except AgriError as e:
            print(f"\n ! {e}"); city = None; continue
        choice = input("[s]ort [f]ilter [c]hange city [r]efresh [q]uit >") .strip().lower()
        if choice == "q": break
        elif choice =="c": city, sort, filt = None, "date", "all"
        elif choice =="s": sort = pick("Sort by", SORTS, sort)
        elif choice == "f": filt = pick("show", FILTERS, filt)
    print(" Goodbye, happy farming!\n")
    
def pick(label, options, current):
    value = input(f" {label} ({'/'.join(options)}): ").strip().lower()
    if value in options: return value
    print(f" ! '{value}' is not an option, keeping '{current}'."); return current
    
class Handler(BaseHTTPRequestHandler):
    """Plain-text HTTP access for the load balancer: GET /?city=Kigali&sort=rain&filter=dry"""
    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}
        status = 200
        if url.path == "/health":
            body = "OK"
        elif q.get("sort","date") not in SORTS or q.get("filter", "all") not in FILTERS:
            status, body = 400, f"Invalid option. sort: {', '.join(SORTS)} | filter: {','.join(FILTERS)}"
        elif "city" not in q:
            body = "Agricast is running. Try: curl 'http://<server>/?city=Kigali&sort=rain&filter=dry'"
        else:
            try:
                body = report(q["city"], q.get("sort", "date"), q.get("filter", "all"))
            except AgriError as e:
                status, body = 400, f"Error: {e}"
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("X-Served-By", socket.gethostname())
        self.end_headers()
        self.wfile.write((body + "\n").encode())
                    
def main():
    load_env()
    p = argparse.ArgumentParser(description="AgriCast: 5-day farm weather advisor")
    p.add_argument("city", nargs="?", help="city to forecast (omit for interactive mode)")
    p.add_argument("--sort", choices=SORTS, default="date", help= "sort days by this column")
    p.add_argument("--filter", choices=FILTERS, default="all", help="show only these days")
    p.add_argument("--serve", type=int, metavar="PORT", help="run as an HTTP service on PORT")
    args = p.parse_args()
    if args.serve:
        print(f"AgriCast serving on port {args.serve}")
        HTTPServer(("0.0.0.0", args.serve), Handler).serve_forever()
    elif args.city:
        try:
            print(report(args.city, args.sort, args.filter))
        except AgriError as e:
             sys.exit(f"Error: {e}")
    else:
        try:
            interactive()
        except (KeyboardInterrupt, EOFError):
            print("\n Goodbye !")

if __name__ == "__main__":
    main()
    
            
                                                   