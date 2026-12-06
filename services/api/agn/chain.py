"""Loopback Anvil adapter. Signing stays in its ephemeral unlocked accounts."""
from functools import lru_cache
import json
import os
from pathlib import Path
import subprocess
from urllib.parse import urlsplit

from fastapi import HTTPException
from web3 import Web3

ROOT = Path(__file__).resolve().parents[3]
CHAIN_ID = 31337
MAX_UINT = 2**256 - 1
EVENTS = {
    "LoanFunded": "LOAN_FUNDED", "RepaymentReceived": "REPAYMENT_RECEIVED",
    "DefaultSettled": "DEFAULT_SETTLED", "GuaranteeClaimed": "GUARANTEE_CLAIMED",
}


@lru_cache
def artifacts():
    solc = os.getenv("AGN_SOLC", str(ROOT / "infra/.local/tools" / ("solc.exe" if os.name == "nt" else "solc")))
    subprocess.run(["forge", "build", "--offline", "--use", solc], cwd=ROOT / "contracts",
                   check=True, capture_output=True, timeout=45)
    directory = ROOT / "contracts/out/Network.sol"
    return {name: json.loads((directory / f"{name}.json").read_text(encoding="utf-8"))
            for name in ("LoanManager", "MockUSDC", "CollateralVault", "LiquidityVault")}


@lru_cache
def client():
    url = os.environ["AGN_RPC_URL"]
    parts = urlsplit(url)
    if (parts.scheme, parts.hostname, parts.path, parts.query, parts.username) != ("http", "127.0.0.1", "", "", None):
        raise RuntimeError("AGN requires the launcher loopback Anvil endpoint")
    web3 = Web3(Web3.HTTPProvider(url, request_kwargs={"timeout": 5}))
    if web3.eth.chain_id != CHAIN_ID or "anvil" not in web3.client_version.lower():
        raise RuntimeError("AGN requires local Anvil chain 31337")
    return web3


def instance(name, address=None):
    artifact = artifacts()[name]
    return client().eth.contract(address=address, abi=artifact["abi"], bytecode=artifact["bytecode"]["object"])


def send(call, sender):
    web3 = client()
    if sender not in web3.eth.accounts:
        raise HTTPException(409, "This signer belongs to an earlier local chain")
    receipt = web3.eth.wait_for_transaction_receipt(call.transact({"from": sender}), timeout=12)
    if receipt.status != 1:
        raise HTTPException(409, "Local transaction reverted")
    return receipt


def identity():
    web3 = client()
    return web3.to_hex(web3.eth.get_block(0).hash) + ":" + web3.eth.accounts[0]


def deploy(amounts):
    lender, *agents = client().eth.accounts
    receipt = send(instance("LoanManager").constructor(), lender)
    manager = instance("LoanManager", receipt.contractAddress)
    addresses = {
        "loanManager": manager.address, "token": manager.functions.token().call(),
        "collateralVault": manager.functions.collateralVault().call(),
        "liquidityVault": manager.functions.liquidityVault().call(),
    }
    token = instance("MockUSDC", addresses["token"])
    custody = instance("CollateralVault", addresses["collateralVault"])
    cash = instance("LiquidityVault", addresses["liquidityVault"])
    liquidity = 650_000_000
    send(manager.functions.mintDemo(lender, liquidity), lender)
    send(token.functions.approve(cash.address, liquidity), lender)
    send(cash.functions.deposit(liquidity), lender)
    for owner, amount in zip(agents, amounts, strict=False):
        send(manager.functions.mintDemo(owner, amount), lender)
        send(token.functions.approve(custody.address, amount), owner)
        send(custody.functions.deposit(amount), owner)
    return addresses, agents


def now():
    return client().eth.get_block("latest").timestamp


def loan_key(identifier):
    return Web3.keccak(text=str(identifier))


def confirmed_events(manager, key):
    """Discover chain logs and match each to its successful transaction receipt."""
    web3 = client()
    results = []
    receipts = {}
    for name, kind in EVENTS.items():
        decoder = getattr(manager.events, name)
        for log in decoder.get_logs(from_block=0, to_block="latest", argument_filters={"loanId": key}):
            tx_hash = web3.to_hex(log.transactionHash)
            if tx_hash not in receipts:
                receipts[tx_hash] = web3.eth.get_transaction_receipt(log.transactionHash)
            receipt = receipts[tx_hash]
            if receipt.status != 1 or not any(
                item.logIndex == log.logIndex and item.address == manager.address for item in receipt.logs
            ):
                continue
            results.append((log.blockNumber, log.logIndex, tx_hash, kind, log.args))
    return sorted(results)



def advance_to(timestamp):
    """Move the isolated demo clock forward using Anvil's development controls."""
    web3 = client()
    if timestamp <= now():
        return
    for method, params in (("evm_setNextBlockTimestamp", [timestamp]), ("evm_mine", [])):
        reply = web3.provider.make_request(method, params)
        if "error" in reply:
            raise HTTPException(409, "Anvil could not advance the demo clock")