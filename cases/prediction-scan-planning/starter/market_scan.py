"""Tiny in-memory stand-in for a manifest-backed batch reader."""
from dataclasses import dataclass
from pathlib import PurePosixPath


@dataclass(frozen=True)
class FileTask:
    path: str
    declared_size: int
    size: int
    partition: str
    deletion: bool
    rows: tuple


class Table:
    def __init__(self, snapshots):
        self.snapshots = snapshots
        self.events = []

    def scan(self, snapshot, predicate, columns):
        return Scan(self, snapshot, predicate, tuple(columns))


class Scan:
    def __init__(self, table, snapshot, predicate, columns):
        self.table, self.snapshot = table, snapshot
        self.predicate, self.columns = predicate, columns

    def plan_files(self):
        """Return a single-pass iterable; each call is an expensive plan."""
        self.table.events.append(('plan', self.snapshot))
        yield from self.table.snapshots[self.snapshot]

    def reader_for(self, tasks):
        """Build a batch reader from explicit tasks, preserving scan settings."""
        return Reader(self, tasks)

    def to_batch_reader(self):
        return self.reader_for(self.plan_files())


class Reader:
    def __init__(self, scan, tasks):
        self.scan, self.tasks = scan, iter(tasks)
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.closed = True
        self.scan.table.events.append(('close', self.scan.snapshot))

    def __iter__(self):
        for task in self.tasks:
            if self.closed:
                raise RuntimeError('reader closed')
            self.scan.table.events.append(('read', task))
            yield [{c: row[c] for c in self.scan.columns}
                   for row in task.rows if self.scan.predicate(row)]

    def read_all(self):
        return [row for batch in self for row in batch]


def planned_scan(table, snapshot, predicate, columns, seals):
    scan = table.scan(snapshot, predicate, columns)
    for task in scan.plan_files():
        path = PurePosixPath(task.path)
        if not path.is_relative_to('/synthetic') or '..' in path.parts:
            raise ValueError('path outside root')
        if task.size != task.declared_size or task.deletion:
            raise ValueError('extent changed or unsupported delete files')
        if task.partition in seals:
            raise ValueError('partition sealed')
    return scan


def query(table, snapshot, predicate, columns, seals=()):
    with planned_scan(table, snapshot, predicate, columns, seals).to_batch_reader() as reader:
        return reader.read_all()


def retained_counts(table, snapshot, fragments, seals=()):
    """Count retained rows for each (symbol, lower-inclusive, upper-exclusive)."""
    def matches(row, fragment):
        symbol, lower, upper = fragment
        return row['symbol'] == symbol and lower <= row['time'] < upper

    counts = dict.fromkeys(fragments, 0)
    scan = planned_scan(table, snapshot, lambda row: any(matches(row, f) for f in fragments),
                        ('symbol', 'time'), seals)
    with scan.to_batch_reader() as reader:
        for batch in reader:
            for fragment in fragments:
                counts[fragment] += sum(matches(row, fragment) for row in batch)
    return counts
