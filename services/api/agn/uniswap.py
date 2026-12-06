"""Read-only Uniswap v3 market reference for synthetic stress scenarios."""
from decimal import Decimal, localcontext
from functools import lru_cache
import os

from fastapi import APIRouter, Depends, HTTPException
from requests.exceptions import RequestException
from web3 import Web3
from web3.exceptions import Web3Exception

from .storage import scope

router = APIRouter()
CHAIN_ID = 1
RPC_URL = "https://ethereum-rpc.publicnode.com"
FACTORY = "0x1F98431c8aD98523631AE4a59f267346ea31F984"
USDC = "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48"
WETH = "0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2"
FEE = 500
WINDOW = 3600
FACTORY_ABI = [{
    "type": "function", "name": "getPool", "stateMutability": "view",
    "inputs": [{"type": "address"}, {"type": "address"}, {"type": "uint24"}],
    "outputs": [{"type": "address"}],
}]
POOL_ABI = [{
    "type": "function", "name": "observe", "stateMutability": "view",
    "inputs": [{"type": "uint32[]"}],
    "outputs": [{"type": "int56[]"}, {"type": "uint160[]"}],
}]


def window_prices(ticks):
    """Return two WETH prices in USDC base units and a signed move in basis points."""
    oldest, middle, latest = ticks
    with localcontext() as context:
        context.prec = 55
        # USDC is token0. The tick quotes raw token1 per token0, so invert
        # and scale by the raw units in one WETH.
        basis = Decimal("1.0001")
        previous = Decimal(10**18) * basis ** (Decimal(oldest - middle) / WINDOW)
        current = Decimal(10**18) * basis ** (Decimal(middle - latest) / WINDOW)
        move_bps = int((current / previous - 1) * 10000)
    return int(previous), int(current), move_bps


@lru_cache(maxsize=1)
def market_client():
    endpoint = os.getenv("AGN_UNISWAP_RPC_URL") or RPC_URL
    return Web3(Web3.HTTPProvider(endpoint, request_kwargs={"timeout": 5},
                                 exception_retry_configuration=None))


@lru_cache(maxsize=32)
def pool_reference(block_number, block_hash, timestamp):
    client = market_client()
    factory = client.eth.contract(address=FACTORY, abi=FACTORY_ABI)
    pool = factory.functions.getPool(USDC, WETH, FEE).call(block_identifier=block_number)
    if int(pool, 16) == 0:
        raise HTTPException(503, "Uniswap v3 pool unavailable at the requested block")
    contract = client.eth.contract(address=pool, abi=POOL_ABI)
    ticks, _ = contract.functions.observe([2 * WINDOW, WINDOW, 0]).call(block_identifier=block_number)
    previous, current, movement = window_prices(ticks)
    return {
        "protocol": "Uniswap v3", "pair": "WETH/USDC", "chainId": CHAIN_ID,
        "factory": FACTORY, "pool": pool, "feeTier": FEE, "blockNumber": str(block_number),
        "blockHash": block_hash, "timestamp": timestamp, "windowSeconds": WINDOW,
        "previousPriceBaseUnits": str(previous), "currentPriceBaseUnits": str(current),
        "changeBps": movement, "scenarioShockBps": min(10_000, abs(movement)),
    }


def reference(block_number=None):
    try:
        client = market_client()
        if client.eth.chain_id != CHAIN_ID:
            raise HTTPException(503, "Uniswap market reference requires an Ethereum mainnet RPC")
        finalized = client.eth.get_block("finalized")
        if block_number is not None and block_number > finalized.number:
            raise HTTPException(422, "Uniswap market reference block must be finalized")
        block = finalized if block_number in (None, finalized.number) else client.eth.get_block(block_number)
        return pool_reference(block.number, client.to_hex(block.hash), block.timestamp)
    except (Web3Exception, RequestException, OSError):
        raise HTTPException(503, "Uniswap market data unavailable. Try another RPC or use a manual shock.") from None


@router.get("/market/uniswap/reference")
def current_reference(_org=Depends(scope)):
    return reference()
