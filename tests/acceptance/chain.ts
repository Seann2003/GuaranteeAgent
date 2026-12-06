import { expect } from "@playwright/test";
import {
  createPublicClient, http, isAddressEqual, parseAbi, parseEventLogs,
  type Address, type Hex,
} from "viem";

export const rpc = createPublicClient({
  transport: http(process.env.AGN_RPC_URL, { timeout: 5000, retryCount: 0 }),
});
export const chainId = Number(process.env.AGN_CHAIN_ID);

export const tokenAbi = parseAbi([
  "function balanceOf(address owner) view returns (uint256)",
  "function totalSupply() view returns (uint256)",
  "event Transfer(address indexed from, address indexed to, uint256 value)",
]);
export const vaultAbi = parseAbi([
  "function collateral(address owner) view returns (uint256 free, uint256 locked)",
  "event LoanFunded(bytes32 indexed loanId, address indexed borrower, uint256 amount)",
  "event RepaymentReceived(bytes32 indexed loanId, address indexed borrower, uint256 amount)",
  "event GuaranteeClaimed(bytes32 indexed loanId, address indexed guarantor, uint256 amount)",
  "event DefaultSettled(bytes32 indexed loanId, uint256 recovery, uint256 loss)",
]);
export type Deployment = { token: Address; collateralVault: Address; liquidityVault: Address; loanManager: Address };

export async function assertDeployment(deployment: Deployment) {
  expect(await rpc.getChainId()).toBe(chainId);
  expect(chainId).toBe(31337);
  for (const address of Object.values(deployment)) {
    expect(await rpc.getCode({ address })).toMatch(/^0x[0-9a-f]{2,}$/i);
  }
}

export function tokenBalance(token: Address, owner: Address) {
  return rpc.readContract({ address: token, abi: tokenAbi, functionName: "balanceOf", args: [owner] });
}

export function supply(token: Address) {
  return rpc.readContract({ address: token, abi: tokenAbi, functionName: "totalSupply" });
}

export function position(vault: Address, owner: Address) {
  return rpc.readContract({ address: vault, abi: vaultAbi, functionName: "collateral", args: [owner] });
}

export type ConfirmedAction = {
  type: "LOAN_FUNDED" | "REPAYMENT_RECEIVED" | "DEFAULT_SETTLED";
  mode: "local-chain";
  confirmationStatus: "confirmed";
  chainId: number;
  transactionHash: Hex;
  blockNumber: string;
  logIndex: number;
};

export async function receipt(deployment: Deployment, action: ConfirmedAction) {
  expect(action).toMatchObject({ mode: "local-chain", chainId, confirmationStatus: "confirmed" });
  expect(action.transactionHash).toMatch(/^0x[0-9a-f]{64}$/i);
  const value = await rpc.getTransactionReceipt({ hash: action.transactionHash });
  expect(value.status).toBe("success");
  expect(value.blockNumber).toBe(BigInt(action.blockNumber));
  expect(value.to).toBeTruthy();
  expect(value.logs.some(log => isAddressEqual(log.address, deployment.loanManager) &&
    log.logIndex === action.logIndex)).toBe(true);
  return value;
}

export async function assertTransfer(
  deployment: Deployment, action: ConfirmedAction, loanId: Hex,
  eventName: "LoanFunded" | "RepaymentReceived", borrower: Address,
  from: Address, to: Address, amount: bigint,
) {
  const value = await receipt(deployment, action);
  const log = parseEventLogs({ abi: vaultAbi, eventName, logs: value.logs })
    .find(item => isAddressEqual(item.address, deployment.loanManager) && item.logIndex === action.logIndex);
  expect(log?.args.loanId).toBe(loanId);
  expect(log?.args.borrower.toLowerCase()).toBe(borrower.toLowerCase());
  expect(log?.args.amount).toBe(amount);
  const transfers = parseEventLogs({ abi: tokenAbi, eventName: "Transfer", logs: value.logs });
  expect(transfers.some(item => isAddressEqual(item.address, deployment.token) &&
    isAddressEqual(item.args.from, from) && isAddressEqual(item.args.to, to) && item.args.value === amount)).toBe(true);
}

export async function matureLoan(timestamp: number) {
  const url = new URL(process.env.AGN_RPC_URL!);
  if (url.hostname !== "127.0.0.1" || await rpc.getChainId() !== 31337) {
    throw new Error("Time control requires isolated Anvil on loopback.");
  }
  for (const [method, params] of [["evm_setNextBlockTimestamp", [timestamp + 1]], ["evm_mine", []]] as const) {
    const response = await fetch(url, {
      method: "POST", headers: { "content-type": "application/json" },
      body: JSON.stringify({ jsonrpc: "2.0", id: 1, method, params }),
      signal: AbortSignal.timeout(5000),
    });
    expect(response.ok).toBe(true);
    const body = await response.json();
    expect(body.error).toBeUndefined();
  }
  expect((await rpc.getBlock()).timestamp).toBeGreaterThan(BigInt(timestamp));
}
