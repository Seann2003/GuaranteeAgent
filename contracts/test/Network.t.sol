// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

import "../src/Network.sol";

interface Vm {
    function prank(address) external;
    function expectRevert() external;
    function warp(uint256) external;
}

contract NetworkTest {
    Vm constant vm = Vm(address(uint160(uint256(keccak256("hevm cheat code")))));
    LoanManager manager;
    MockUSDC token;
    CollateralVault vault;
    LiquidityVault cash;
    address constant borrower = address(100);
    address constant donor = address(200);
    bytes32 constant id = bytes32(uint256(1));

    function setUp() public {
        manager = new LoanManager();
        token = manager.token();
        vault = manager.collateralVault();
        cash = manager.liquidityVault();
        deposit(borrower, 300);
        deposit(donor, 500);
        manager.mintDemo(address(this), 600);
        token.approve(address(cash), 600);
        cash.deposit(600);
    }

    function deposit(address owner, uint256 amount) private {
        manager.mintDemo(owner, amount);
        vm.prank(owner);
        token.approve(address(vault), amount);
        vm.prank(owner);
        vault.deposit(amount);
    }

    function authorize(uint256 amount, uint256 own, uint256 cap) private {
        vm.prank(borrower);
        manager.authorize(id, borrower, amount, 100, own, 100);
        vm.prank(donor);
        manager.authorize(id, borrower, amount, 100, cap, 100);
    }

    function fund(uint256 amount, uint256 own, uint256 cap) private {
        LoanManager.Pledge[] memory list = new LoanManager.Pledge[](1);
        list[0] = LoanManager.Pledge(donor, cap);
        manager.fund(id, borrower, amount, 100, own, list);
    }

    function open() private {
        authorize(500, 300, 200);
        fund(500, 300, 200);
    }

    function pay(uint256 amount) private {
        vm.prank(borrower);
        token.approve(address(manager), amount);
        vm.prank(borrower);
        manager.repay(id, amount, keccak256(abi.encode(amount)));
    }

    function testInsufficientLiquidity() public {
        authorize(700, 300, 400);
        vm.expectRevert();
        fund(700, 300, 400);
    }

    function testUnauthorizedCommitment() public {
        vm.prank(borrower);
        manager.authorize(id, borrower, 500, 100, 300, 100);
        vm.expectRevert();
        fund(500, 300, 200);
    }

    function testOverPledge() public {
        authorize(500, 300, 200);
        vm.prank(donor);
        vault.withdraw(400);
        vm.expectRevert();
        fund(500, 300, 200);
    }

    function testLockedWithdrawalRejected() public {
        open();
        vm.prank(borrower);
        vm.expectRevert();
        vault.withdraw(1);
    }

    function testInvalidMaturityAndExpiry() public {
        vm.expectRevert();
        manager.authorize(id, borrower, 500, block.timestamp, 300, block.timestamp);
        vm.expectRevert();
        manager.authorize(id, borrower, 500, 100, 300, 99);
    }

    function testDuplicateClaim() public {
        open();
        vm.warp(101);
        manager.settle(id);
        (, uint256 locked) = vault.collateral(donor);
        require(locked == 0);
        vm.expectRevert();
        manager.settle(id);
    }

    function testPartialRepayment() public {
        open();
        pay(100);
        (,, uint256 outstanding,,, uint8 status) = manager.loans(id);
        (, uint256 locked) = vault.collateral(borrower);
        require(outstanding == 400 && status == 1 && locked == 300);
    }

    function testDefaultConservation() public {
        open();
        vm.warp(101);
        manager.settle(id);
        require(token.balanceOf(address(cash)) == 600 && token.balanceOf(borrower) == 500);
        require(token.balanceOf(address(vault)) == 300 && token.totalSupply() == 1400);
    }

    function testCommitmentNonce() public {
        authorize(500, 300, 200);
        vm.prank(donor);
        vm.expectRevert();
        manager.authorize(id, borrower, 500, 100, 201, 100);
        fund(500, 300, 200);
        vm.expectRevert();
        fund(500, 300, 200);
    }

    function testClaimCap() public {
        open();
        pay(150);
        vm.warp(101);
        manager.settle(id);
        (uint256 free,) = vault.collateral(donor);
        require(free == 450);
    }

    function testFullRepaymentReleases() public {
        open();
        pay(500);
        (uint256 free, uint256 locked) = vault.collateral(donor);
        require(free == 500 && locked == 0);
    }

    function testDefaultBeforeMaturityRejected() public {
        open();
        vm.warp(100);
        vm.expectRevert();
        manager.settle(id);
    }

    function testDuplicateSettlement() public {
        open();
        pay(500);
        vm.warp(101);
        vm.expectRevert();
        manager.settle(id);
    }

    function testFuzzConservation(uint256 raw) public {
        open();
        pay(raw % 499 + 1);
        vm.warp(101);
        manager.settle(id);
        require(token.balanceOf(address(cash)) == 600);
        require(token.balanceOf(address(vault)) + token.balanceOf(borrower) + 600 == token.totalSupply());
    }

    function testFuzzClaimCap(uint256 raw) public {
        uint256 cap = raw % 300 + 1;
        authorize(300 + cap, 300, cap);
        fund(300 + cap, 300, cap);
        vm.warp(101);
        manager.settle(id);
        (uint256 free, uint256 locked) = vault.collateral(donor);
        require(free == 500 - cap && locked == 0);
    }
}

contract CustodyHandler {
    MockUSDC immutable token;
    CollateralVault immutable vault;

    constructor(MockUSDC asset, CollateralVault custody) {
        token = asset;
        vault = custody;
        token.approve(address(vault), type(uint256).max);
    }

    function deposit(uint256 raw) external {
        vault.deposit(raw % (token.balanceOf(address(this)) + 1));
    }

    function withdraw(uint256 raw) external {
        (uint256 free,) = vault.collateral(address(this));
        vault.withdraw(raw % (free + 1));
    }
}

contract NetworkInvariant {
    LoanManager manager;
    CustodyHandler handler;
    address[] private targets;

    function setUp() public {
        manager = new LoanManager();
        handler = new CustodyHandler(manager.token(), manager.collateralVault());
        manager.mintDemo(address(handler), 1000);
        targets.push(address(handler));
    }

    function targetContracts() external view returns (address[] memory) { return targets; }

    function invariantCustody() public view {
        CollateralVault vault = manager.collateralVault();
        (uint256 free, uint256 locked) = vault.collateral(address(handler));
        require(free + locked == manager.token().balanceOf(address(vault)));
    }

    function invariantConservation() public view {
        MockUSDC token = manager.token();
        require(token.balanceOf(address(handler)) + token.balanceOf(address(manager.collateralVault())) == token.totalSupply());
    }
}
