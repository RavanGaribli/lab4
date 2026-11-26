import random
from dataclasses import dataclass

MASK64 = (1 << 64) - 1


def is_prime(n):
    if n < 2:
        return False
    if n % 2 == 0:
        return n == 2
    i = 3
    while i * i <= n:
        if n % i == 0:
            return False
        i += 2
    return True


def next_prime(n):
    p = n + 1
    while not is_prime(p):
        p += 1
    return p


def prime_at_least(n):
    return n if is_prime(n) else next_prime(n)


def poly_hash(s, a):
    h = 0
    for ch in s:
        h = (h * a + ord(ch)) & MASK64
    return h


DIVISION, MAD = "division", "mad"
P = 2147483647


class Compressor:
    def __init__(self, mode=DIVISION, seed=42):
        rng = random.Random(seed)
        self.mode = mode
        self.a = rng.randint(1, P - 1)
        self.b = rng.randint(0, P - 1)

    def __call__(self, k, n):
        if self.mode == DIVISION:
            return k % n
        return ((self.a * (k % P) + self.b) % P) % n


# ================================================================ TAPŞIRIQ 1
@dataclass
class Book:
    isbn: str
    title: str = ""
    author: str = ""
    is_available: bool = True


class SeparateChainingHash:
    MIN_SIZE = 11

    def __init__(self, initial_size=11, mode=DIVISION, poly_a=37, auto_resize=True):
        self.table = [[] for _ in range(prime_at_least(max(initial_size, self.MIN_SIZE)))]
        self.size = 0
        self.poly_a = poly_a
        self.comp = Compressor(mode)
        self.auto_resize = auto_resize
        self.collisions = 0

    def _index(self, key, n):
        return self.comp(poly_hash(key, self.poly_a), n)

    def insert(self, book):
        bucket = self.table[self._index(book.isbn, len(self.table))]
        for x in bucket:
            if x.isbn == book.isbn:
                return False
        if bucket:
            self.collisions += 1
        bucket.append(book)
        self.size += 1
        if self.auto_resize and self.load_factor() >= 1.0:
            self._rehash(next_prime(2 * len(self.table)))
        return True

    def remove(self, isbn):
        bucket = self.table[self._index(isbn, len(self.table))]
        for i, x in enumerate(bucket):
            if x.isbn == isbn:
                del bucket[i]
                self.size -= 1
                if (self.auto_resize and self.load_factor() < 0.25
                        and len(self.table) > self.MIN_SIZE):
                    n = max(self.MIN_SIZE, next_prime(len(self.table) // 2))
                    if n < len(self.table):
                        self._rehash(n)
                return True
        return False

    def find_by_isbn(self, isbn):
        probes = 0
        for x in self.table[self._index(isbn, len(self.table))]:
            probes += 1
            if x.isbn == isbn:
                return x, probes
        return None, probes

    def load_factor(self):
        return self.size / len(self.table)

    def max_chain_length(self):
        return max(len(b) for b in self.table)

    def _rehash(self, new_n):
        nt = [[] for _ in range(new_n)]
        for bucket in self.table:
            for b in bucket:
                nt[self._index(b.isbn, new_n)].append(b)
        self.table = nt


# ================================================================ TAPŞIRIQ 2
LINEAR, QUADRATIC = "linear", "quadratic"
EMPTY, ACTIVE, DELETED = 0, 1, 2


class OpenAddressingHash:
    def __init__(self, initial_size=11, mode=QUADRATIC, auto_rehash=True, poly_a=37):
        n = prime_at_least(max(initial_size, 3))
        self.keys = [None] * n
        self.state = [EMPTY] * n
        self.mode = mode
        self.auto_rehash = auto_rehash
        self.poly_a = poly_a
        self.active = 0
        self.deleted = 0
        self.collisions = 0
        self.failed = 0

    def _home(self, key):
        return poly_hash(key, self.poly_a) % len(self.keys)

    def _next(self, idx, i):
        if self.mode == LINEAR:
            return (idx + 1) % len(self.keys)
        return (idx + 2 * i - 1) % len(self.keys)

    def _locate(self, key):
        n = len(self.keys)
        idx = self._home(key)
        probes, collide, slot = 0, 0, None
        for i in range(1, n + 1):
            probes += 1
            st = self.state[idx]
            if st == EMPTY:
                if slot is None:
                    slot = idx
                return None, probes, slot, collide
            if st == ACTIVE:
                if self.keys[idx] == key:
                    return idx, probes, slot, collide
                if slot is None:
                    collide += 1
            elif slot is None:
                slot = idx
            idx = self._next(idx, i)
        return None, probes, slot, collide

    def _insert_impl(self, key, count_stats):
        found, _, slot, collide = self._locate(key)
        if found is not None:
            return False
        if slot is None:
            if count_stats:
                self.failed += 1
            return False
        if self.state[slot] == DELETED:
            self.deleted -= 1
        self.keys[slot] = key
        self.state[slot] = ACTIVE
        self.active += 1
        if count_stats:
            self.collisions += collide
        return True

    def insert(self, ip):
        if not self._insert_impl(ip, True):
            return False
        if self.auto_rehash and self.load_factor() > 0.5:
            self._rehash(next_prime(2 * len(self.keys)))
        return True

    def remove(self, ip):
        idx = self._locate(ip)[0]
        if idx is None:
            return False
        self.state[idx] = DELETED
        self.active -= 1
        self.deleted += 1
        return True

    def contains(self, ip):
        idx, probes, _, _ = self._locate(ip)
        return idx is not None, probes

    def load_factor(self):
        return self.active / len(self.keys)

    def max_cluster_length(self):
        best = cur = 0
        for st in self.state:
            cur = 0 if st == EMPTY else cur + 1
            best = max(best, cur)
        return best

    def _rehash(self, new_n):
        old_keys, old_state = self.keys, self.state
        self.keys = [None] * new_n
        self.state = [EMPTY] * new_n
        self.active = 0
        self.deleted = 0
        for k, st in zip(old_keys, old_state):
            if st == ACTIVE:
                self._insert_impl(k, False)


def generate_keys(count, seed=42):
    rng = random.Random(seed)
    seen = set()
    keys = []
    while len(keys) < count:
        k = "978" + "".join(rng.choice("0123456789") for _ in range(10))
        if k not in seen:
            seen.add(k)
            keys.append(k)
    return keys


failed_checks = 0


def check(cond, msg):
    global failed_checks
    if not cond:
        failed_checks += 1
        print("  [FAIL]", msg)


def test_separate_chaining():
    print("Tapsiriq 1 testleri (Separate Chaining + resize)")
    h = SeparateChainingHash(11, MAD, 37)
    keys = generate_keys(200, 1)
    start = len(h.table)
    for k in keys:
        check(h.insert(Book(k, "T " + k, "A")), "insert")
    check(not h.insert(Book(keys[0])), "duplicate rejected")
    check(len(h.table) > start and is_prime(len(h.table)), "growth to prime")
    check(h.load_factor() < 1.0, "load factor < 1")
    grown = len(h.table)
    check(all(h.find_by_isbn(k)[0] is not None for k in keys), "all found")
    for k in keys[:190]:
        check(h.remove(k), "remove")
    check(not h.remove(keys[0]), "double remove")
    check(len(h.table) < grown and is_prime(len(h.table)), "shrink to prime")
    check(all(h.find_by_isbn(k)[0] is None for k in keys[:190]), "removed gone")
    check(all(h.find_by_isbn(k)[0] is not None for k in keys[190:]), "rest kept")
    print(f"  cedvel olcusu: {start} -> {grown} -> {len(h.table)}")


def test_open_addressing(mode, name):
    print(f"Tapsiriq 2 testleri ({name} + lazy deletion + rehash)")
    h = OpenAddressingHash(11, mode, True)
    ips = generate_keys(300, 2)
    start = len(h.keys)
    for ip in ips:
        check(h.insert(ip), "insert")
    check(not h.insert(ips[0]), "duplicate rejected")
    check(h.load_factor() <= 0.5, "load factor <= 0.5")
    check(len(h.keys) > start and is_prime(len(h.keys)), "growth to prime")
    for i in range(0, len(ips), 2):
        check(h.remove(ips[i]), "remove")
    for i, ip in enumerate(ips):
        check(h.contains(ip)[0] == (i % 2 == 1), "lazy deletion keeps chain")
    for i in range(0, len(ips), 2):
        check(h.insert(ips[i]), "reinsert into DELETED")
    check(all(h.contains(ip)[0] for ip in ips), "all found")
    check(h.active == len(ips), "size")


# ================================================================ Tapşırıq 3
def run_chaining(keys, count, unseen_from, n, comp, a):
    h = SeparateChainingHash(n, comp, a, auto_resize=False)
    for k in keys[:count]:
        h.insert(Book(k, "Title " + k, "Author"))
    succ = sum(h.find_by_isbn(k)[1] for k in keys[:count]) / count
    unseen = keys[unseen_from:]
    unsucc = sum(h.find_by_isbn(k)[1] for k in unseen) / len(unseen)
    return dict(collisions=h.collisions, max_len=h.max_chain_length(),
                succ=succ, unsucc=unsucc, failed=0)


def run_open(keys, count, unseen_from, n, mode, a):
    h = OpenAddressingHash(n, mode, auto_rehash=False, poly_a=a)
    ok = [k for k in keys[:count] if h.insert(k)]
    succ = sum(h.contains(k)[1] for k in ok) / len(ok)
    unseen = keys[unseen_from:]
    unsucc = sum(h.contains(k)[1] for k in unseen) / len(unseen)
    return dict(collisions=h.collisions, max_len=h.max_cluster_length(),
                succ=succ, unsucc=unsucc, failed=h.failed)


def experiments():
    n = 10007
    extra = 1000
    max_count = round(0.9 * n)
    keys = generate_keys(max_count + extra, 42)
    unseen_from = max_count

    print("\n=== Eksperiment A: 5000 acar, N = 10007, a = 1 vs a = 37 ===")
    print(f"{'Usul':<26}{'a':>4}{'Kolliziya':>12}{'MaxLen':>8}{'OrtProbe':>10}")
    for a in (1, 37):
        runs = [
            ("Chaining (k mod N)", lambda: run_chaining(keys, 5000, unseen_from, n, DIVISION, a)),
            ("Chaining (MAD)", lambda: run_chaining(keys, 5000, unseen_from, n, MAD, a)),
            ("Linear Probing", lambda: run_open(keys, 5000, unseen_from, n, LINEAR, a)),
            ("Quadratic Probing", lambda: run_open(keys, 5000, unseen_from, n, QUADRATIC, a)),
        ]
        for name, fn in runs:
            m = fn()
            print(f"{name:<26}{a:>4}{m['collisions']:>12}{m['max_len']:>8}{m['succ']:>10.3f}")

    print("\n=== Eksperiment B: yuk faktoru (a = 37, N = 10007) ===")
    print(f"{'lambda':<8}{'Usul':<20}{'Uguruzlu':>10}{'Ugursuz':>10}{'Alinmayan':>10}")
    with open("lambda_results.csv", "w") as f:
        f.write("lambda,method,successful_probes,unsuccessful_probes,failed_inserts\n")
        for lam in (0.25, 0.50, 0.75, 0.90):
            count = round(lam * n)
            rows = [
                ("Separate Chaining", run_chaining(keys, count, unseen_from, n, DIVISION, 37)),
                ("Linear Probing", run_open(keys, count, unseen_from, n, LINEAR, 37)),
                ("Quadratic Probing", run_open(keys, count, unseen_from, n, QUADRATIC, 37)),
            ]
            for name, m in rows:
                print(f"{lam:<8.2f}{name:<20}{m['succ']:>10.3f}{m['unsucc']:>10.3f}{m['failed']:>10}")
                f.write(f"{lam},{name},{m['succ']},{m['unsucc']},{m['failed']}\n")
    print("\nNetice lambda_results.csv faylina yazildi.")


if __name__ == "__main__":
    test_separate_chaining()
    test_open_addressing(LINEAR, "Linear")
    test_open_addressing(QUADRATIC, "Quadratic")
    print("Testler:", "HAMISI KECDI" if failed_checks == 0 else "XETALAR VAR")
    experiments()