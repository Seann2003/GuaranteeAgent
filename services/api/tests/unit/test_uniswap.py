from services.api.agn.uniswap import WINDOW, window_prices


def test_unchanged_tick_produces_zero_move():
    tick = 200_000
    before, after, move = window_prices([0, tick * WINDOW, 2 * tick * WINDOW])
    assert before == after
    assert 1_000_000_000 < after < 10_000_000_000
    assert move == 0


def test_weth_price_moves_in_the_opposite_direction_to_the_pool_tick():
    base = 200_000 * WINDOW
    before, lower, loss = window_prices([0, base, base * 2 + 100 * WINDOW])
    same_before, higher, gain = window_prices([0, base, base * 2 - 100 * WINDOW])
    assert same_before == before
    assert lower < before < higher
    assert loss == -99
    assert gain == 100
