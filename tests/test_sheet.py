import numpy as np
import pandas as pd

from trapsched.sheet import _runs, write_columns


class FakeWorksheet:
    def __init__(self, values):
        self.values = values
        self.updates = None

    def get_all_values(self):
        return self.values

    def batch_update(self, updates, value_input_option):
        self.updates = updates


def test_runs():
    assert _runs([2, 3, 4, 7, 9, 10]) == [(2, 4), (7, 7), (9, 10)]
    assert _runs([]) == []


def test_write_matches_rows_by_name():
    # a colleague inserted "New" between A and B after we read the sheet
    ws = FakeWorksheet([["Name", "Note", "Visi TN"],
                        ["A", "x", "-"], ["New", "", ""], ["B", "y", "-"]])
    df = pd.DataFrame({"Name": ["A", "B"], "Visi TN": ["18:30 - 20:00", np.nan]})
    skipped = write_columns(ws, df, ["Visi TN"], keys=["A", "B"])
    assert skipped == []
    assert ws.updates == [{"range": "C2:C2", "values": [["18:30 - 20:00"]]},
                          {"range": "C4:C4", "values": [[""]]}]


def test_write_skips_missing_and_duplicate_keys():
    ws = FakeWorksheet([["Name", "Visi TN"], ["A", "-"], ["A", "-"]])
    df = pd.DataFrame({"Name": ["A", "Gone"], "Visi TN": ["x", "y"]})
    assert write_columns(ws, df, ["Visi TN"], keys=["A", "Gone"]) == ["A", "Gone"]
    assert ws.updates is None
