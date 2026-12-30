import pandas as pd

from app.seed.generate import END, START, generate


def test_dataset_has_the_promised_size(frames):
    sizes = {name: len(frame) for name, frame in frames.items()}
    assert sizes["customers"] == 10_000
    assert sizes["orders"] == 30_000
    assert sizes["products"] == 150
    assert sizes["campaigns"] == 40
    assert frames["operating_expenses"]["month"].nunique() == 24
    assert frames["orders"]["order_date"].min() == START
    assert frames["orders"]["order_date"].max() == END


def test_same_seed_gives_the_same_data(frames):
    for name, frame in generate().items():
        pd.testing.assert_frame_equal(frame, frames[name])


def test_order_totals_match_their_lines(frames):
    items = frames["order_items"]
    totals = (items["quantity"] * items["unit_price"]).groupby(items["order_id"]).sum()
    assert (totals.to_numpy() - frames["orders"]["subtotal"].to_numpy()).round(2).any() == False  # noqa: E712


def test_nobody_buys_before_they_were_acquired(frames):
    orders, customers = frames["orders"], frames["customers"]
    acquired = customers["acquired_on"].to_numpy()[orders["customer_id"] - 1]
    assert (orders["order_date"].to_numpy() >= acquired).all()


def test_late_deliveries_make_customers_lapse(frames):
    """The cause planted in the data is really there, not just described in the docs."""
    orders = frames["orders"][frames["orders"]["status"] != "cancelled"]
    days = pd.to_datetime(orders["order_date"])
    recent = orders[(days >= "2026-08-01") & (days < "2026-09-15")]
    last_order = orders.groupby("customer_id")["order_date"].max()
    returned = last_order.loc[recent["customer_id"]].to_numpy() > recent["order_date"].to_numpy()
    late = (recent["delivery_days"] > 6).to_numpy(dtype=bool)
    assert returned[late].mean() < 0.75 * returned[~late].mean()
