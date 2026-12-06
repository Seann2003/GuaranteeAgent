// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

contract MockUSDC {
    string public constant name = "Mock USD Coin";
    string public constant symbol = "mockUSDC";
    uint8 public constant decimals = 6;
    address immutable minter = msg.sender;
    uint256 public totalSupply;
    mapping(address => uint256) public balanceOf;
    mapping(address => mapping(address => uint256)) public allowance;

    event Transfer(address indexed from, address indexed to, uint256 value);
    event Approval(address indexed owner, address indexed spender, uint256 value);

    function mint(address to, uint256 value) external {
        require(msg.sender == minter && to != address(0), "mint");
        totalSupply += value;
        balanceOf[to] += value;
        emit Transfer(address(0), to, value);
    }

    function approve(address spender, uint256 value) external returns (bool) {
        allowance[msg.sender][spender] = value;
        emit Approval(msg.sender, spender, value);
        return true;
    }

    function transfer(address to, uint256 value) external returns (bool) {
        move(msg.sender, to, value);
        return true;
    }

    function transferFrom(address from, address to, uint256 value) external returns (bool) {
        allowance[from][msg.sender] -= value;
        move(from, to, value);
        return true;
    }

    function move(address from, address to, uint256 value) private {
        require(to != address(0), "destination");
        balanceOf[from] -= value;
        balanceOf[to] += value;
        emit Transfer(from, to, value);
    }
}

contract CollateralVault {
    struct Position { uint256 free; uint256 locked; }
    mapping(address => Position) public collateral;
    MockUSDC immutable token;
    address immutable manager = msg.sender;

    constructor(MockUSDC asset) { token = asset; }

    function deposit(uint256 amount) external {
        collateral[msg.sender].free += amount;
        require(token.transferFrom(msg.sender, address(this), amount));
    }

    function withdraw(uint256 amount) external {
        collateral[msg.sender].free -= amount;
        require(token.transfer(msg.sender, amount));
    }

    function lock(address owner, uint256 amount) external {
        require(msg.sender == manager, "manager");
        collateral[owner].free -= amount;
        collateral[owner].locked += amount;
    }

    function resolve(address owner, uint256 amount, uint256 claim, address lender) external {
        require(msg.sender == manager && claim <= amount, "claim");
        collateral[owner].locked -= amount;
        collateral[owner].free += amount - claim;
        if (claim != 0) require(token.transfer(lender, claim));
    }
}

contract LiquidityVault {
    MockUSDC immutable token;
    address immutable manager = msg.sender;

    constructor(MockUSDC asset) { token = asset; }

    function deposit(uint256 amount) external {
        require(token.transferFrom(msg.sender, address(this), amount));
    }

    function disburse(address borrower, uint256 amount) external {
        require(msg.sender == manager, "manager");
        require(token.transfer(borrower, amount));
    }
}

contract LoanManager {
    struct Approval { bytes32 terms; uint256 expiry; }
    struct Pledge { address owner; uint256 cap; }
    struct Loan {
        address borrower;
        uint256 principal;
        uint256 outstanding;
        uint256 maturity;
        uint256 own;
        uint8 status;
    }

    MockUSDC public immutable token;
    CollateralVault public immutable collateralVault;
    LiquidityVault public immutable liquidityVault;
    address public immutable lender = msg.sender;
    mapping(bytes32 => Loan) public loans;
    mapping(bytes32 => mapping(bytes32 => bool)) public paymentUsed;
    mapping(bytes32 => Pledge[]) private pledges;
    mapping(bytes32 => mapping(address => Approval)) public approvals;

    event LoanFunded(bytes32 indexed loanId, address indexed borrower, uint256 amount);
    event RepaymentReceived(bytes32 indexed loanId, address indexed borrower, uint256 amount);
    event GuaranteeClaimed(bytes32 indexed loanId, address indexed guarantor, uint256 amount);
    event DefaultSettled(bytes32 indexed loanId, uint256 recovery, uint256 loss);

    constructor() {
        token = new MockUSDC();
        collateralVault = new CollateralVault(token);
        liquidityVault = new LiquidityVault(token);
    }

    function mintDemo(address recipient, uint256 amount) external {
        require(msg.sender == lender, "lender");
        token.mint(recipient, amount);
    }

    function authorize(
        bytes32 id, address borrower, uint256 amount, uint256 maturity, uint256 cap, uint256 expiry
    ) external {
        require(loans[id].status == 0 && approvals[id][msg.sender].terms == bytes32(0), "commitment used");
        require(cap > 0 && cap <= amount && maturity > block.timestamp && expiry >= maturity, "terms");
        approvals[id][msg.sender] = Approval(keccak256(abi.encode(borrower, amount, maturity, cap)), expiry);
    }

    function consume(
        bytes32 id, address owner, address borrower, uint256 amount, uint256 maturity, uint256 cap
    ) private {
        Approval memory approval = approvals[id][owner];
        require(approval.expiry >= maturity &&
            approval.terms == keccak256(abi.encode(borrower, amount, maturity, cap)), "approval");
        delete approvals[id][owner];
        collateralVault.lock(owner, cap);
    }

    function fund(
        bytes32 id, address borrower, uint256 amount, uint256 maturity, uint256 own, Pledge[] calldata guarantees
    ) external {
        require(msg.sender == lender && loans[id].status == 0, "funding");
        require(borrower != address(0) && amount > 0 && own > 0 && maturity > block.timestamp, "loan terms");
        require(guarantees.length <= 8 && token.balanceOf(address(liquidityVault)) >= amount, "liquidity");
        loans[id] = Loan(borrower, amount, amount, maturity, own, 1);
        consume(id, borrower, borrower, amount, maturity, own);
        uint256 coverage = own;
        for (uint256 i; i < guarantees.length; ++i) {
            Pledge calldata pledge = guarantees[i];
            require(pledge.owner != borrower && pledge.cap > 0, "pledge");
            consume(id, pledge.owner, borrower, amount, maturity, pledge.cap);
            pledges[id].push(pledge);
            coverage += pledge.cap;
        }
        require(coverage == amount, "coverage");
        liquidityVault.disburse(borrower, amount);
        emit LoanFunded(id, borrower, amount);
    }

    function repay(bytes32 id, uint256 amount, bytes32 operation) external {
        Loan storage loan = loans[id];
        require(loan.status == 1 && msg.sender == loan.borrower && amount > 0 && amount <= loan.outstanding, "repayment");
        require(!paymentUsed[id][operation], "payment used");
        paymentUsed[id][operation] = true;
        loan.outstanding -= amount;
        if (loan.outstanding == 0) {
            loan.status = 2;
            resolve(id, loan, 0);
        }
        require(token.transferFrom(msg.sender, address(liquidityVault), amount));
        emit RepaymentReceived(id, msg.sender, amount);
    }

    function settle(bytes32 id) external {
        Loan storage loan = loans[id];
        require(loan.status == 1 && block.timestamp > loan.maturity, "default eligibility");
        uint256 outstanding = loan.outstanding;
        loan.status = 3;
        loan.outstanding = 0;
        uint256 loss = resolve(id, loan, outstanding);
        emit DefaultSettled(id, outstanding - loss, loss);
    }

    function resolve(bytes32 id, Loan storage loan, uint256 shortfall) private returns (uint256) {
        address cash = address(liquidityVault);
        uint256 claim = shortfall < loan.own ? shortfall : loan.own;
        collateralVault.resolve(loan.borrower, loan.own, claim, cash);
        shortfall -= claim;
        Pledge[] storage list = pledges[id];
        for (uint256 i; i < list.length; ++i) {
            Pledge memory pledge = list[i];
            claim = shortfall < pledge.cap ? shortfall : pledge.cap;
            collateralVault.resolve(pledge.owner, pledge.cap, claim, cash);
            if (claim != 0) emit GuaranteeClaimed(id, pledge.owner, claim);
            shortfall -= claim;
        }
        return shortfall;
    }
}
