import httpx

from disha.db import _Tx
from disha.neon import HttpCursor, NeonHttp


class Fake(NeonHttp):
    def __init__(self):
        self.sent = []

    def run(self, queries):
        self.sent.append([q for q, _ in queries])
        return [[{"id": 7}] if "RETURNING" in q or q.startswith("SELECT") else [] for q, _ in queries]


def test_writes_are_batched_and_reads_see_them():
    f = Fake()
    cur = HttpCursor(f)
    t = _Tx(cur, True)
    t.run("DELETE FROM a WHERE user_id=?", ("u",))
    t.many("INSERT INTO a(x,y) VALUES (?,?)", [(1, "p"), (2, "q")])
    assert f.sent == []
    assert t.one("SELECT id FROM a WHERE user_id=?", ("u",)) == {"id": 7}
    assert f.sent[0] == ["DELETE FROM a WHERE user_id=$1", "INSERT INTO a(x,y) VALUES ($1,$2)", "INSERT INTO a(x,y) VALUES ($1,$2)"]
    assert f.sent[1] == ["SELECT id FROM a WHERE user_id=$1"]


def test_insert_returns_id_and_discard_drops_unsent_writes():
    f = Fake()
    cur = HttpCursor(f)
    t = _Tx(cur, True)
    assert t.insert("INSERT INTO a(x) VALUES (?)", (1,)) == 7
    t.run("UPDATE a SET x=?", (2,))
    cur.discard()
    cur.flush()
    assert len(f.sent) == 1


def test_response_values_are_typed():
    def handler(request):
        return httpx.Response(200, json={"fields": [{"name": "n", "dataTypeID": 20}, {"name": "v", "dataTypeID": 701}, {"name": "b", "dataTypeID": 16}, {"name": "s", "dataTypeID": 25}],
                                         "rows": [{"n": "5", "v": "2.5", "b": "t", "s": "hi"}]})
    n = NeonHttp("postgresql://u:p@ep-x.region.aws.neon.tech/db?sslmode=require")
    n.client = httpx.Client(transport=httpx.MockTransport(handler))
    assert n.run([("SELECT 1", [])]) == [[{"n": 5, "v": 2.5, "b": True, "s": "hi"}]]
