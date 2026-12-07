import pytest

from services.batch import BatchFileError, read_csv_bytes, validate_batch

COLUMNS = [f"V{i}" for i in range(1, 29)] + ["Amount"]
HEADER = ",".join(COLUMNS)


def row(amount="10", v3="0"):
    values = ["0"] * 28
    values[2] = v3
    return ",".join(values + [amount])


def test_valid_file_with_extra_columns():
    data = (HEADER + ",Class,Time\n" + row() + ",0,5\n" + row("25.5") + ",1,6\n").encode()
    result = validate_batch(read_csv_bytes(data, 100), COLUMNS)
    assert len(result.valid) == 2 and result.rejected.empty
    assert result.ignored_columns == ["Class", "Time"]
    assert list(result.valid.columns) == COLUMNS
    assert result.valid.index.tolist() == [1, 2]


def test_invalid_rows_are_rejected_not_imputed():
    data = (HEADER + "\n" + row() + "\n" + row(amount="") + "\n" + row(v3="abc") + "\n" + row(amount="-3") + "\n" + row(v3="inf") + "\n").encode()
    result = validate_batch(read_csv_bytes(data, 100), COLUMNS)
    assert result.valid.index.tolist() == [1]
    reasons = dict(zip(result.rejected["row"], result.rejected["reason"]))
    assert reasons[2] == "Missing value in Amount"
    assert reasons[3] == "Non-numeric value in V3"
    assert reasons[4] == "Negative Amount"
    assert reasons[5] == "Infinite value"


@pytest.mark.parametrize("data, message", [
    (b"", "empty"),
    ((HEADER + "\n").encode(), "no transaction rows"),
    (b"Amount,V1\n1,2\n", "Missing required columns"),
    (("Amount," + HEADER + "\n").encode() + b"1\n", "Duplicate column names"),
    (b"\xff\xfe\x00bad", "UTF-8"),
])
def test_unusable_files_raise_clear_errors(data, message):
    with pytest.raises(BatchFileError, match=message):
        validate_batch(read_csv_bytes(data, 100), COLUMNS)


def test_row_limit_is_enforced():
    data = (HEADER + "\n" + "\n".join(row() for _ in range(6)) + "\n").encode()
    with pytest.raises(BatchFileError, match="more than 5"):
        read_csv_bytes(data, 5)
