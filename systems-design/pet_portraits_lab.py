"""Pet Portraits: a lab for the Shiproom systems design course, It Worked in the Demo.

Run it with Python 3.9 or later. It needs no packages, network or account, and it
deletes its temporary database when it finishes.

    python3 pet_portraits_lab.py            every experiment
    python3 pet_portraits_lab.py request    01  where the time goes in one click
    python3 pet_portraits_lab.py storage    02  why a redeploy loses photos
    python3 pet_portraits_lab.py monitoring 03  why an average hides a slow page
    python3 pet_portraits_lab.py index      04  why the gallery stops coping
    python3 pet_portraits_lab.py servers    05  why a second server logs people out
    python3 pet_portraits_lab.py cdn        06  why photos crawl far from home
    python3 pet_portraits_lab.py cache      07  why a cache can still leave the database busy
    python3 pet_portraits_lab.py queue      08  why slow AI calls freeze the whole app
    python3 pet_portraits_lab.py charge     09  why one order is charged twice
    python3 pet_portraits_lab.py limits     10  why a bot can spend your AI budget
    python3 pet_portraits_lab.py outage     11  why retries can keep a provider down
    python3 pet_portraits_lab.py replicas   12  why your own vote disappears
    python3 pet_portraits_lab.py shards     13  why splitting a database can change nothing

Each experiment says which numbers it measured on your computer and which come from
a simulation. The simulated traffic is the same on every run, so your simulated
numbers should match the guide. Your measured times will not.
"""
import argparse
from collections import deque
from contextlib import closing
import heapq
from pathlib import Path
import random
import sqlite3
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

# ------------------------------------------------------------------ traffic


def arrivals(per_second, seconds, seed):
    """Random but repeatable arrival times."""
    dice, now, times = random.Random(seed), 0.0, []
    while True:
        now += dice.expovariate(per_second)
        if now >= seconds:
            return times
        times.append(now)


def serve(jobs, slots):
    """Run jobs through a fixed number of slots, first come, first served.

    Each job is (arrives, name, work, patience). Someone who has waited longer than
    their patience leaves. Returns {name: [seconds until finished, or None if they left]}.
    """
    free_at, results = [0.0] * slots, {}
    waiting = deque(sorted(jobs))
    while waiting:
        arrives, name, work, patience = waiting.popleft()
        start = max(arrives, free_at[0])
        if start - arrives > patience:
            results.setdefault(name, []).append(None)
            continue
        heapq.heapreplace(free_at, start + work)
        results.setdefault(name, []).append(start + work - arrives)
    return results


def within(results, seconds):
    """Percentage of people who got an answer in time. Leaving counts as a failure."""
    return 100 * sum(r is not None and r <= seconds for r in results) / len(results)


# ------------------------------------------------------------------ chapter 01


def request_experiment():
    print("\nREQUEST: opening the gallery for the first time (simulated)")
    app, database = 2, 4
    print(f"  The app works for {app} ms and the database for {database} ms. Looking up the address takes 20 ms.")
    for place, trip in (("40 ms round trip, same region", 40), ("200 ms round trip, far away", 200)):
        # A new visitor makes three round trips: connect, agree on encryption, then ask.
        travel = 20 + 3 * trip
        total = travel + app + database
        parts = (("travel", travel), ("app", app), ("database", database))
        shares = ", ".join(f"{name} {100 * part / total:.0f}%" for name, part in parts)
        print(f"  {place}: {total} ms in total. {shares}")
        print(f"    App code twice as fast: {total - app / 2:.0f} ms. Next click, already connected: {trip + app + database} ms")


# ------------------------------------------------------------------ chapter 02


def storage_experiment():
    print("\nSTORAGE: one photo a minute from launch, then a redeploy at 3 pm on day three (simulated with real files)")
    minutes = 2 * 24 * 60 + 15 * 60
    midnight = 2 * 24 * 60
    with TemporaryDirectory(prefix="pet-portraits-") as folder:
        root = Path(folder)
        disk, backup, bucket = root / "server-1", root / "backup", root / "object-storage"
        for place in (disk, backup, bucket):
            place.mkdir()
        with closing(sqlite3.connect(root / "app.sqlite")) as db:
            db.execute("CREATE TABLE photos (name TEXT)")
            for minute in range(minutes):
                if minute == midnight:
                    for photo in disk.iterdir():
                        (backup / photo.name).write_bytes(photo.read_bytes())
                name = f"pet-{minute}.jpg"
                (disk / name).write_bytes(b"woof")
                (bucket / name).write_bytes(b"woof")
                db.execute("INSERT INTO photos VALUES (?)", (name,))
            for photo in disk.iterdir():
                photo.unlink()
            disk.rmdir()
            new_disk = root / "server-2"
            new_disk.mkdir()
            names = [row[0] for row in db.execute("SELECT name FROM photos")]
        print(f"  The database still lists {len(names):,} photos. How many can people open?")
        for label, place in (("server's own disk", new_disk), ("last night's backup", backup), ("object storage", bucket)):
            found = sum((place / name).exists() for name in names)
            print(f"    {label}: {100 * found / len(names):.0f}% ({len(names) - found:,} missing)")


# ------------------------------------------------------------------ chapter 03


def monitoring_experiment():
    print("\nMONITORING: 1,000 visits, and 1 in 20 is slow (simulated)")
    fast = {"app": 40, "photos": 60, "database": 100}
    slow = {"app": 40, "photos": 160, "database": 1800}
    visits = sorted([sum(fast.values())] * 950 + [sum(slow.values())] * 50)
    print(f"  Average: {sum(visits) / len(visits):.0f} ms. Typical visit: {visits[500]} ms. Slowest 1 in 20: {visits[950]} ms")
    total = sum(slow.values())
    print("  One slow visit: " + ", ".join(f"{name} {spent} ms" for name, spent in slow.items()))
    for name in slow:
        print(f"    make the {name} twice as fast: removes {100 * slow[name] / 2 / total:.0f}% of the wait")


# ------------------------------------------------------------------ chapter 04

PORTRAITS = 50_000
GALLERY = "SELECT id, title, votes FROM portraits WHERE public=1 ORDER BY created_at DESC LIMIT 20"
INDEX = "CREATE INDEX newest_public ON portraits(public, created_at)"


def fill(db):
    dice = random.Random(4)
    db.execute("CREATE TABLE portraits (id INTEGER PRIMARY KEY, title TEXT, votes INTEGER,"
               " public INTEGER, created_at INTEGER, prompt TEXT)")
    db.executemany("INSERT INTO portraits VALUES (?,?,?,?,?,?)", (
        (n, f"Portrait {n}", dice.randrange(500), dice.random() < 0.8, dice.randrange(10**9),
         "a very good dog in the style of an old oil painting, " * 8)
        for n in range(PORTRAITS)))
    db.commit()


def steps(db, sql):
    """Count the instructions the database engine runs for one query."""
    count = 0

    def tick():
        nonlocal count
        count += 1

    db.set_progress_handler(tick, 1)
    db.execute(sql).fetchall()
    db.set_progress_handler(None, 1)
    return count


def milliseconds(db, sql, runs=60):
    def once():
        start = perf_counter()
        db.execute(sql).fetchall()
        return 1000 * (perf_counter() - start)

    once()
    return median(once() for _ in range(runs))


def index_experiment():
    print(f"\nINDEX: the newest 20 public portraits out of {PORTRAITS:,}")
    with TemporaryDirectory(prefix="pet-portraits-") as folder:
        with closing(sqlite3.connect(Path(folder) / "app.sqlite")) as db:
            fill(db)
            for label in ("without an index", "with an index"):
                if label.startswith("with an"):
                    db.execute(INDEX)
                plan = "; ".join(row[3] for row in db.execute("EXPLAIN QUERY PLAN " + GALLERY))
                print(f"  {label}: {steps(db, GALLERY):,} engine steps, {milliseconds(db, GALLERY):.2f} ms (measured)")
                print(f"    plan: {plan}")
    print("  Simulated minute: 400 gallery visits a second and a small database with 1 core.")
    print("  A query takes 4 ms without the index and 0.1 ms with it. People leave after 10 seconds.")
    for label, servers, query in (("1 app server, no index", 1, 0.004), ("4 app servers, no index", 4, 0.004),
                                  ("1 app server, index", 1, 0.0001)):
        print(f"    {label}: {within(gallery_minute(servers, query), 1):.0f}% of visits answered within 1 second")


def gallery_minute(servers, query):
    """Each visit needs 2 ms on an app server, then one query on the only database."""
    visits = arrivals(400, 60, seed=1)
    ready = serve([(t, "page", 0.002, 10) for t in visits], slots=servers)["page"]
    # Take the time already spent out of each person's patience.
    queries = [(t + spent, "query", query, 10 - spent) for t, spent in zip(visits, ready)]
    answers = serve(queries, slots=1)["query"]
    return [None if wait is None else spent + wait for spent, wait in zip(ready, answers)]


# ------------------------------------------------------------------ chapter 05


def stay_logged_in(plan, people=1000, clicks=10):
    """Percentage of clicks that find a session. Server 0 is replaced halfway through."""
    dice = random.Random(5)
    remembers = [set(), set()]  # what each server holds in its own memory
    shared = set()
    home = {}
    for person in range(people):
        home[person] = dice.randrange(2)
        remembers[home[person]].add(person)
        shared.add(person)
    found = 0
    for click in range(clicks):
        if click == clicks // 2:
            remembers[0] = set()
        for person in range(people):
            server = home[person] if plan == "sticky" else dice.randrange(2)
            found += person in (shared if plan == "shared" else remembers[server])
    return 100 * found / (people * clicks)


def servers_experiment():
    print("\nSERVERS: 800 visits a second, 2 ms of app work each (simulated)")
    visits = [(t, "page", 0.002, 10) for t in arrivals(800, 60, seed=5)]
    for servers in (1, 2):
        print(f"  {servers} server{'s' * (servers > 1)}: {within(serve(visits, servers)['page'], 1):.0f}% answered within 1 second")
    print("  1,000 people log in and click 10 times. One of two servers is replaced halfway through.")
    for label, plan in (("sessions in memory, any server", "any"), ("sessions in memory, same server each time", "sticky"),
                        ("sessions in the database, any server", "shared")):
        print(f"    {label}: {stay_logged_in(plan):.0f}% of clicks stay logged in")


# ------------------------------------------------------------------ chapter 06


def photo_ms(trip, connected=False):
    """A 200 KB photo. A new connection starts slowly and doubles what it sends each trip."""
    sent, window, trips = 0, 14.6, 0
    while sent < 200:
        sent, window, trips = sent + window, 2 * window, trips + 1
    return (0 if connected else 20 + 2 * trip) + trips * trip


def cdn_experiment():
    print("\nCDN: 50,000 photo views from 5 regions, 1 near the storage and 4 far away (simulated)")
    near, far, edge = 40, 200, 10
    print(f"  One 200 KB photo takes {photo_ms(near)} ms nearby, {photo_ms(far)} ms far away and {photo_ms(edge)} ms from a CDN.")
    dice, photos = random.Random(6), 2000
    popularity = [1 / (rank + 1) for rank in range(photos)]
    views = [(dice.randrange(5), photo) for photo in dice.choices(range(photos), popularity, k=50_000)]
    distance = lambda region: near if region == 0 else far
    direct = [photo_ms(distance(region)) for region, _ in views]
    copies, through_cdn, first_views = set(), [], []
    for view in views:
        extra = 0
        if view not in copies:
            copies.add(view)
            extra = photo_ms(distance(view[0]), connected=True)
            first_views.append(photo_ms(edge) + extra)
        through_cdn.append(photo_ms(edge) + extra)
    for label, times in (("no CDN", direct), ("CDN, first view of a photo in a region", first_views),
                         ("CDN, all views", through_cdn)):
        print(f"    {label}: {within(times, 500):.0f}% of photos arrive within half a second")
    print(f"  The CDN had to go back to the storage for {100 * len(first_views) / len(views):.0f}% of views.")


# ------------------------------------------------------------------ chapter 07


def top_pets(plan, seconds=120, count=0.5, keep=10):
    """200 visits a second to a page whose query takes half a second, beside 20 a second to the gallery.

    One database core does all the work in order. Returns the waits for each page and the counts run.
    """
    visits = [(t, "top pets") for t in arrivals(200, seconds, seed=7)] + [(t, "gallery") for t in arrivals(20, seconds, seed=8)]
    database_free, fresh_until, rebuilding_until, counts = 0.0, -1.0, -1.0, 0
    waits, refills = {"top pets": [], "gallery": []}, deque()
    for t, page in sorted(visits):
        while refills and refills[0] <= t:
            fresh_until = refills.popleft() + keep
        if page == "gallery":
            database_free = max(database_free, t) + 0.0001
            waits[page].append(database_free - t)
        elif plan != "none" and t < fresh_until:
            waits[page].append(0.005)
        elif plan == "one at a time" and t < rebuilding_until:
            # Someone is already counting. Use the old answer, or wait if there is none yet.
            waits[page].append(0.005 if fresh_until > 0 else rebuilding_until - t)
        else:
            database_free = rebuilding_until = max(database_free, t) + count
            counts += 1
            refills.append(database_free)
            waits[page].append(database_free - t)
    return waits, counts


def cache_experiment():
    print("\nCACHE: 200 visits a second to Top Pets and 20 to the gallery, for 2 minutes (simulated)")
    print("  Counting the votes for Top Pets takes the database half a second.")
    for label, plan in (("no cache", "none"), ("keep the answer 10 seconds", "simple"),
                        ("keep it 10 seconds, one recount at a time", "one at a time")):
        waits, counts = top_pets(plan)
        print(f"    {label}: Top Pets {within(waits['top pets'], 1):.0f}%, gallery {within(waits['gallery'], 1):.0f}%"
              f" answered within 1 second. {counts:,} counts run")


# ------------------------------------------------------------------ chapter 08


def launch(slots, workers=None, minutes=5):
    """20 gallery visits and 2 portrait orders a second. Each portrait takes the AI 30 seconds."""
    seconds = 60 * minutes
    gallery = [(t, "gallery", 0.05, 10) for t in arrivals(20, seconds, seed=1)]
    ordered = arrivals(2, seconds, seed=2)
    if workers is None:
        return serve(gallery + [(t, "order", 30, 60) for t in ordered], slots), None
    app = serve(gallery + [(t, "order", 0.05, 10) for t in ordered], slots)
    accepted = [t + wait for t, wait in zip(ordered, app["order"]) if wait is not None]
    finished = serve([(t, "portrait", 30, float("inf")) for t in accepted], workers)["portrait"]
    return app, (accepted, finished, seconds)


def queue_experiment():
    print("\nQUEUE: 20 gallery visits and 2 portrait orders a second for 5 minutes (simulated)")
    print("  The AI takes 30 seconds per portrait. A slot is one request the app servers can handle at a time.")
    for label, slots, workers in (("20 slots, waiting for the AI", 20, None), ("40 slots, waiting for the AI", 40, None),
                                  ("20 slots and a queue, 70 workers", 20, 70),
                                  ("20 slots and a queue, 30 workers", 20, 30)):
        app, portraits = launch(slots, workers)
        print(f"  {label}: {within(app['gallery'], 1):.0f}% of gallery visits answered within 1 second")
        if portraits:
            accepted, finished, end = portraits
            late = sum(t + wait > end + 30 for t, wait in zip(accepted, finished))
            print(f"    typical portrait ready after {median(finished):.0f} seconds,"
                  f" longest {max(finished):.0f}. Still waiting to start at the end: {late}")
        else:
            orders = app["order"]
            print(f"    {sum(r is None for r in orders)} of {len(orders)} people ordering a portrait gave up")


# ------------------------------------------------------------------ chapter 09


class PaymentProvider:
    """Charges a card. If it has seen the key before, it returns the first receipt."""

    def __init__(self):
        self.charges, self.receipts = [], {}

    def charge(self, customer, key=None):
        if key is not None and key in self.receipts:
            return self.receipts[key]
        self.charges.append(customer)
        receipt = len(self.charges)
        if key is not None:
            self.receipts[key] = receipt
        return receipt


def sell_portraits(button_disabled, use_key, customers=1000):
    dice, provider, queue = random.Random(9), PaymentProvider(), deque()
    for customer in range(customers):
        clicks = 2 if dice.random() < 0.03 else 1
        for click in range(1 if button_disabled else clicks):
            # Both clicks come from the same order form, so they carry the same key.
            queue.append((customer, f"order-{customer}"))
    crashes = {n for n in range(len(queue)) if dice.random() < 0.05}
    delivery = 0
    while queue:
        customer, key = queue.popleft()
        provider.charge(customer, key if use_key else None)
        if delivery in crashes:
            queue.append((customer, key))  # the worker died before it could say "done"
        delivery += 1
    once = sum(provider.charges.count(customer) == 1 for customer in range(customers))
    return 100 * once / customers, len(provider.charges) - customers


def charge_experiment():
    print("\nCHARGE: 1,000 orders. 3% are double-clicked, and 5% of deliveries crash after charging (simulated)")
    for label, button, key in (("no protection", False, False), ("button disabled after one click", True, False),
                               ("a key for each order", False, True)):
        once, extra = sell_portraits(button, key)
        print(f"    {label}: {once:.0f}% of customers charged exactly once, {extra} extra charges")


# ------------------------------------------------------------------ chapter 10


def one_hour(limit_by, allowed):
    """Real people and one bot order portraits for an hour. Returns accepted and refused counts."""
    dice, orders = random.Random(10), []
    for person in range(400):
        address = "office" if person < 60 else f"home-{person}"
        for _ in range(dice.randint(1, 3)):
            orders.append((dice.random() * 3600, "real", f"person-{person}", address))
    for n in range(10_000):
        orders.append((dice.random() * 3600, "bot", f"fake-{n % 20}", f"rented-{n % 200}"))
    tokens, counts = {}, {"real": 0, "bot": 0, "refused": 0}
    for now, who, account, address in sorted(orders):
        if limit_by:
            # A token bucket: it starts full, each order takes one token, and tokens drip back.
            name = account if limit_by == "account" else address
            left, last = tokens.get(name, (allowed, now))
            left = min(allowed, left + (now - last) * allowed / 3600)
            if left < 1:
                tokens[name] = (left, now)
                counts["refused"] += who == "real"
                continue
            tokens[name] = (left - 1, now)
        counts[who] += 1
    return counts


def limits_experiment():
    print("\nLIMITS: one hour, 400 real people and a bot that sends 10,000 orders (simulated)")
    print("  The bot rents 200 addresses and has 20 accounts. We assume each portrait costs you $0.04.")
    for label, limit_by, allowed in (("no limit", None, 0), ("10 an hour for each address", "address", 10),
                                     ("5 an hour for each account", "account", 5)):
        counts = one_hour(limit_by, allowed)
        total = counts["real"] + counts["bot"]
        print(f"    {label}: {100 * counts['real'] / total:.0f}% of AI spending goes to real people."
              f" The bot costs ${0.04 * counts['bot']:.2f}. Real orders refused: {counts['refused']}")


# ------------------------------------------------------------------ chapter 11


BUSY = 10  # the provider refuses everyone in any second with more new calls than this


def outage(policy, workers=70, minutes=20, seed=11):
    """The AI provider fails every call for 2 minutes. Returns the share of orders finished and failed calls.

    A portrait takes 30 seconds. An error comes back after 1 second. The circuit breaker
    stops calling after 5 failures in a row, tests with one call every 10 seconds, and
    then lets work back in at no more than 5 new calls a second.
    """
    dice, seconds = random.Random(seed), 60 * minutes
    down_from, down_until = 300, 420
    ordered = deque(arrivals(2, seconds, seed=seed))
    total, waiting, done, failed = len(ordered), 0, 0, 0
    free_at, tries, painting = [0] * workers, [0] * workers, [False] * workers
    in_a_row, next_test = 0, 0
    for now in range(seconds):
        while ordered and ordered[0] <= now:
            ordered.popleft()
            waiting += 1
        if now == down_from:  # every call in progress is cut off at the same moment
            for w in range(workers):
                if painting[w]:
                    painting[w], waiting, failed, tries[w] = False, waiting + 1, failed + 1, 1
                    in_a_row += 1
                    free_at[w] = now + pause(policy, 1, dice)
        for w in range(workers):
            if painting[w] and free_at[w] <= now:
                painting[w], tries[w], done = False, 0, done + 1
        ready = [w for w in range(workers) if not painting[w] and free_at[w] <= now][:waiting]
        if policy == "breaker":
            if in_a_row < 5:
                ready = ready[:5]
            elif now >= next_test:
                ready, next_test = ready[:1], now + 10
            else:
                ready = []
        refused = down_from <= now < down_until or len(ready) > BUSY
        for w in ready:
            if refused:
                failed, tries[w], in_a_row = failed + 1, tries[w] + 1, in_a_row + 1
                free_at[w] = now + pause(policy, tries[w], dice)
            else:
                waiting, painting[w], free_at[w], in_a_row = waiting - 1, True, now + 30, 0
    return 100 * done / total, failed


def pause(policy, tries, dice):
    """Seconds until a worker tries again, including 1 second to hear the error."""
    if policy in ("at once", "breaker"):  # the breaker does the waiting for everyone
        return 1
    longest = min(60, 2 ** tries)
    return 1 + (longest if policy == "longer" else dice.randint(0, longest))


def outage_experiment():
    print("\nOUTAGE: 2 orders a second for 20 minutes. The AI provider is down for 2 of them (simulated)")
    print("  Typical result of 25 runs with different traffic, with the lowest and highest.")
    for label, policy in (("retry at once", "at once"), ("wait longer each time", "longer"),
                          ("wait longer, at random", "random"), ("circuit breaker", "breaker")):
        runs = [outage(policy, seed=seed) for seed in range(25)]
        shares, failures = sorted(run[0] for run in runs), sorted(run[1] for run in runs)
        print(f"    {label}: {median(shares):.0f}% of orders finished ({shares[0]:.0f} to {shares[-1]:.0f}),"
              f" {median(failures):,.0f} failed calls")


# ------------------------------------------------------------------ chapter 12


def behind(second):
    """How far the replicas lag. Usually a fifth of a second, but 3 seconds during a busy spell."""
    return 3.0 if int(second) % 10 == 9 else 0.2


def own_votes(plan, seconds=60):
    """100 people a second vote, then open another page. Returns two percentages:
    voters who see their own vote within 1 second, and other visitors served within 1 second."""
    dice = random.Random(12)
    visits = [(t, None) for t in arrivals(1400, seconds, seed=12)]
    for t in arrivals(100, seconds, seed=13):
        visits.append((t, "vote"))
        visits.append((t + dice.uniform(0.1, 2), t))  # this visit should show the vote made at time t
    free = {"primary": 0.0, "replica 1": 0.0, "replica 2": 0.0}
    seen, others = [], []
    for now, voted in sorted(visits, key=lambda visit: visit[0]):
        if voted == "vote" or plan == "primary only":
            place = "primary"
        elif plan == "own votes from primary" and voted is not None:
            place = "primary"
        else:
            place = dice.choice(("replica 1", "replica 2"))
        free[place] = max(free[place], now) + 0.001
        if voted == "vote":
            for name in ("replica 1", "replica 2"):  # every copy has to repeat every write
                free[name] = max(free[name], now) + 0.001
        elif voted is not None:
            fresh = place == "primary" or now - voted >= behind(now)
            seen.append(fresh and free[place] - now <= 1)
        else:
            others.append(free[place] - now <= 1)
    return 100 * sum(seen) / len(seen), 100 * sum(others) / len(others)


def replicas_experiment():
    print("\nREPLICAS: 1,500 reads and 100 votes a second, 1 ms each (simulated)")
    print("  After voting, people open another page within 2 seconds. Do they see their own vote?")
    for label, plan in (("one database", "primary only"), ("2 replicas take every read", "all reads"),
                        ("2 replicas, but voters read from the primary", "own votes from primary")):
        voters, others = own_votes(plan)
        print(f"    {label}: {voters:.0f}% see their vote within 1 second. Other visits served: {others:.0f}%")


# ------------------------------------------------------------------ chapter 13


def save_votes(plan, seconds=60):
    """2,400 votes a second. Saving one takes a database 1 ms. Half the votes are for one famous pet."""
    dice, jobs = random.Random(13), {0: [], 1: [], 2: []}
    votes = arrivals(2400, seconds, seed=14)
    if plan == "batches":
        # A worker saves everything that arrived in the last fifth of a second in one go.
        batches, waits, free = {}, [], 0.0
        for t in votes:
            batches.setdefault(int(t * 5), []).append(t)
        for tick in sorted(batches):
            ready = (tick + 1) / 5
            free = max(free, ready) + 0.001 + 0.00005 * len(batches[tick])
            waits += [free - t for t in batches[tick]]
        return waits
    for t in votes:
        pet = 0 if dice.random() < 0.5 else dice.randrange(1, 5000)
        voter = dice.randrange(10**6)
        shard = {"one database": 0, "by date": 2, "by portrait": pet % 3, "by voter": voter % 3}[plan]
        jobs[shard].append((t, "vote", 0.001, 10))
    return [wait for shard in jobs.values() if shard for wait in serve(shard, 1)["vote"]]


def measure_batches(rows=1000):
    """Really save votes one at a time, then all together, and compare."""
    times = []
    # Use a folder beside this file. The usual temporary folder is often in memory, which hides the cost.
    with TemporaryDirectory(prefix="pet-portraits-", dir=Path(__file__).resolve().parent) as folder:
        with closing(sqlite3.connect(Path(folder) / "votes.sqlite", isolation_level=None)) as db:
            db.execute("CREATE TABLE votes (voter INTEGER, portrait INTEGER)")
            for together in (False, True):
                start = perf_counter()
                if together:
                    db.execute("BEGIN")
                for n in range(rows):
                    db.execute("INSERT INTO votes VALUES (?, 1)", (n,))
                if together:
                    db.execute("COMMIT")
                times.append(1000 * (perf_counter() - start))
    return times


def shards_experiment():
    print("\nSHARDS: 2,400 votes a second, and each database can save 1,000 (simulated)")
    for label, plan in (("one database", "one database"), ("3 shards, split by date", "by date"),
                        ("3 shards, split by portrait", "by portrait"), ("3 shards, split by voter", "by voter"),
                        ("one database, votes saved in batches", "batches")):
        print(f"    {label}: {within(save_votes(plan), 1):.0f}% of votes saved within 1 second")
    alone, together = measure_batches()
    print(f"  On your computer, saving 1,000 votes took {alone:.0f} ms one at a time and {together:.0f} ms together (measured).")


EXPERIMENTS = {"request": request_experiment, "storage": storage_experiment, "monitoring": monitoring_experiment,
               "index": index_experiment, "servers": servers_experiment, "cdn": cdn_experiment,
               "cache": cache_experiment, "queue": queue_experiment, "charge": charge_experiment,
               "limits": limits_experiment, "outage": outage_experiment, "replicas": replicas_experiment,
               "shards": shards_experiment}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("experiment", nargs="?", choices=EXPERIMENTS, help="leave out to run them all")
    args = parser.parse_args()
    for name in ([args.experiment] if args.experiment else EXPERIMENTS):
        EXPERIMENTS[name]()


if __name__ == "__main__":
    main()
