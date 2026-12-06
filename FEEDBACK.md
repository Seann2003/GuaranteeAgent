# Uniswap developer feedback

## Integration

Agent Guarantee Network uses the Uniswap v3 WETH/USDC pool as an optional reference for its synthetic Risk Lab. The backend looks up the 0.05% pool through the v3 factory and reads three cumulative ticks with a single `observe` call. It compares two adjacent one-hour prices at a finalized Ethereum block. Operators can apply the magnitude of the move as a hypothetical downside and replay the resulting cascade.

The adapter records the pool address, block number and hash, time windows, and calculated move with the scenario. The lending demo executes local mock-token settlements on Anvil.

## Developer experience

- The Ethereum deployment list made it easy to locate and independently verify the factory.
- The oracle docs explain why converting the arithmetic mean tick gives a geometric mean price. An example that combines inverted token order with mixed token decimals, such as WETH quoted in USDC, would make it easier to check adapters in any language.
- A short reproducible example using historical, finalized block tags would help apps that need to serialize and audit replay inputs. A public RPC can time out or lack older state, so the Risk Lab keeps its manual stress inputs available.

[Uniswap v3 oracle documentation](https://developers.uniswap.org/docs/protocols/v3/concepts/price-oracles) · [AGN adapter](services/api/agn/uniswap.py)
