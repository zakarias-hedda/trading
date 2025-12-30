"""
Interactive Brokers Order Executor
==================================
Handles all order execution and position management via IB Gateway/TWS.
"""

from ibapi.client import EClient
from ibapi.wrapper import EWrapper
from ibapi.contract import Contract
from ibapi.order import Order
from ibapi.execution import ExecutionFilter
import threading
import time
from typing import Dict, Optional, Callable, List
from dataclasses import dataclass
from enum import Enum

from config import (
    IB_HOST,
    IB_PORT,
    IB_CLIENT_ID,
    STOP_LOSS_PERCENT,
    TAKE_PROFIT_PERCENT,
    TRAILING_STOP_PERCENT
)


class OrderStatus(Enum):
    """Order status states."""
    PENDING = "PendingSubmit"
    SUBMITTED = "Submitted"
    FILLED = "Filled"
    CANCELLED = "Cancelled"
    INACTIVE = "Inactive"
    PRESUBMITTED = "PreSubmitted"


@dataclass
class Position:
    """Represents a trading position."""
    symbol: str
    quantity: float
    avg_cost: float
    market_value: float = 0.0
    unrealized_pnl: float = 0.0
    realized_pnl: float = 0.0


@dataclass
class OrderInfo:
    """Stores order information."""
    order_id: int
    symbol: str
    action: str  # BUY or SELL
    quantity: float
    order_type: str
    limit_price: float = 0.0
    stop_price: float = 0.0
    status: str = "Pending"
    filled: float = 0.0
    avg_fill_price: float = 0.0


class IBExecutor(EWrapper, EClient):
    """
    Interactive Brokers order executor.

    Usage:
        executor = IBExecutor()
        executor.connect_and_run()

        # Place orders
        order_id = executor.buy_market("AAPL", 100)
        order_id = executor.sell_limit("AAPL", 100, 155.00)
        order_id = executor.sell_stop("AAPL", 100, 145.00)

        # Check positions
        positions = executor.get_all_positions()
        aapl_pos = executor.get_position("AAPL")

        # Cancel orders
        executor.cancel_order_by_id(order_id)
        executor.cancel_all_orders()

        executor.disconnect()
    """

    def __init__(self):
        EClient.__init__(self, self)
        self.next_order_id: Optional[int] = None
        self.connected = False
        self.connect_event = threading.Event()

        # Data storage
        self.positions: Dict[str, Position] = {}
        self.orders: Dict[int, OrderInfo] = {}
        self.account_summary: Dict[str, str] = {}
        self.executions: List[dict] = []

        # Callbacks for external notification
        self.on_order_status: Optional[Callable] = None
        self.on_position_update: Optional[Callable] = None
        self.on_execution: Optional[Callable] = None

        # Thread safety
        self.lock = threading.Lock()

    # =========================================================================
    # Connection Methods
    # =========================================================================

    def connect_and_run(
        self,
        host: str = IB_HOST,
        port: int = IB_PORT,
        client_id: int = IB_CLIENT_ID,
        timeout: int = 10
    ) -> bool:
        """
        Connect to IB Gateway/TWS and start message processing.

        Returns:
            True if connected successfully, False otherwise
        """
        print(f"Connecting to IB at {host}:{port} (client ID: {client_id})...")

        try:
            self.connect(host, port, client_id)
        except Exception as e:
            print(f"Connection failed: {e}")
            return False

        # Start message processing thread
        api_thread = threading.Thread(target=self.run, daemon=True)
        api_thread.start()

        # Wait for connection confirmation
        if self.connect_event.wait(timeout=timeout):
            print("Connected to IB Gateway")
            time.sleep(0.5)  # Allow initial callbacks to complete

            # Request initial data
            self._request_positions()
            return True
        else:
            print("Connection timeout")
            return False

    def disconnect_and_stop(self):
        """Disconnect from IB."""
        if self.connected:
            self.disconnect()
            self.connected = False
            print("Disconnected from IB Gateway")

    # =========================================================================
    # EWrapper Callbacks - Connection
    # =========================================================================

    def nextValidId(self, orderId: int):
        """Called when connected - provides next valid order ID."""
        self.next_order_id = orderId
        self.connected = True
        self.connect_event.set()
        print(f"Next valid order ID: {orderId}")

    def connectionClosed(self):
        """Called when connection is closed."""
        self.connected = False
        print("Connection to IB closed")

    def error(self, reqId, errorTime, errorCode, errorString, advancedOrderRejectJson=""):
        """Handle errors and info messages."""
        # Info messages (not actual errors)
        info_codes = [2104, 2106, 2107, 2158]
        if errorCode in info_codes:
            print(f"Info [{errorCode}]: {errorString}")
        elif errorCode == 2176:  # Data limit reached
            print(f"Warning: {errorString}")
        elif errorCode == 10089:  # Market data subscription
            pass  # Ignore - using Finnhub for data
        elif errorCode == 300:  # Invalid request
            pass  # Ignore cancel request for non-existent order
        elif errorCode == 202:  # Order cancelled
            print(f"Order {reqId} cancelled")
        else:
            print(f"Error [{errorCode}] (reqId {reqId}): {errorString}")

    # =========================================================================
    # EWrapper Callbacks - Orders
    # =========================================================================

    def orderStatus(
        self, orderId, status, filled, remaining,
        avgFillPrice, permId, parentId, lastFillPrice,
        clientId, whyHeld, mktCapPrice
    ):
        """Handle order status updates."""
        with self.lock:
            if orderId in self.orders:
                self.orders[orderId].status = status
                self.orders[orderId].filled = filled
                self.orders[orderId].avg_fill_price = avgFillPrice

        print(f"Order {orderId}: {status} (filled: {filled}, avg: ${avgFillPrice:.2f})")

        if self.on_order_status:
            self.on_order_status(orderId, status, filled, avgFillPrice)

    def openOrder(self, orderId, contract, order, orderState):
        """Handle open order updates."""
        with self.lock:
            if orderId not in self.orders:
                self.orders[orderId] = OrderInfo(
                    order_id=orderId,
                    symbol=contract.symbol,
                    action=order.action,
                    quantity=order.totalQuantity,
                    order_type=order.orderType,
                    limit_price=getattr(order, 'lmtPrice', 0),
                    stop_price=getattr(order, 'auxPrice', 0),
                    status=orderState.status
                )

    def execDetails(self, reqId, contract, execution):
        """Handle execution details."""
        exec_info = {
            'symbol': contract.symbol,
            'side': execution.side,
            'shares': execution.shares,
            'price': execution.price,
            'time': execution.time,
            'order_id': execution.orderId
        }

        with self.lock:
            self.executions.append(exec_info)

        print(f"Execution: {execution.side} {execution.shares} {contract.symbol} @ ${execution.price:.2f}")

        if self.on_execution:
            self.on_execution(exec_info)

    # =========================================================================
    # EWrapper Callbacks - Positions
    # =========================================================================

    def position(self, account, contract, pos, avgCost):
        """Handle position updates."""
        symbol = contract.symbol
        with self.lock:
            if pos != 0:
                self.positions[symbol] = Position(
                    symbol=symbol,
                    quantity=pos,
                    avg_cost=avgCost
                )
            elif symbol in self.positions:
                del self.positions[symbol]

        print(f"Position: {symbol} = {pos} @ ${avgCost:.2f}")

        if self.on_position_update:
            self.on_position_update(symbol, pos, avgCost)

    def positionEnd(self):
        """Called when all positions have been received."""
        print(f"Positions loaded: {len(self.positions)} positions")

    # =========================================================================
    # EWrapper Callbacks - Account
    # =========================================================================

    def accountSummary(self, reqId, account, tag, value, currency):
        """Handle account summary data."""
        with self.lock:
            self.account_summary[tag] = value
        print(f"Account {tag}: {value} {currency}")

    def accountSummaryEnd(self, reqId):
        """Called when account summary is complete."""
        pass

    # =========================================================================
    # Order Methods
    # =========================================================================

    def _get_next_order_id(self) -> int:
        """Get and increment next order ID."""
        order_id = self.next_order_id
        self.next_order_id += 1
        return order_id

    def _create_stock_contract(self, symbol: str) -> Contract:
        """Create a stock contract."""
        contract = Contract()
        contract.symbol = symbol
        contract.secType = "STK"
        contract.exchange = "SMART"
        contract.currency = "USD"
        return contract

    def _create_order(
        self,
        action: str,
        quantity: int,
        order_type: str,
        limit_price: float = 0,
        stop_price: float = 0,
        trailing_percent: float = 0
    ) -> Order:
        """Create an order object."""
        order = Order()
        order.action = action
        order.totalQuantity = quantity
        order.orderType = order_type
        order.eTradeOnly = ""
        order.firmQuoteOnly = ""

        if order_type == "LMT":
            order.lmtPrice = limit_price
        elif order_type == "STP":
            order.auxPrice = stop_price
        elif order_type == "STP LMT":
            order.lmtPrice = limit_price
            order.auxPrice = stop_price
        elif order_type == "TRAIL":
            order.trailingPercent = trailing_percent

        return order

    def buy_market(self, symbol: str, quantity: int) -> int:
        """Place a market buy order."""
        contract = self._create_stock_contract(symbol)
        order = self._create_order("BUY", quantity, "MKT")
        order_id = self._get_next_order_id()

        with self.lock:
            self.orders[order_id] = OrderInfo(
                order_id=order_id,
                symbol=symbol,
                action="BUY",
                quantity=quantity,
                order_type="MKT"
            )

        self.placeOrder(order_id, contract, order)
        print(f"Placed BUY MARKET order {order_id}: {quantity} {symbol}")
        return order_id

    def sell_market(self, symbol: str, quantity: int) -> int:
        """Place a market sell order."""
        contract = self._create_stock_contract(symbol)
        order = self._create_order("SELL", quantity, "MKT")
        order_id = self._get_next_order_id()

        with self.lock:
            self.orders[order_id] = OrderInfo(
                order_id=order_id,
                symbol=symbol,
                action="SELL",
                quantity=quantity,
                order_type="MKT"
            )

        self.placeOrder(order_id, contract, order)
        print(f"Placed SELL MARKET order {order_id}: {quantity} {symbol}")
        return order_id

    def buy_limit(self, symbol: str, quantity: int, price: float) -> int:
        """Place a limit buy order."""
        contract = self._create_stock_contract(symbol)
        order = self._create_order("BUY", quantity, "LMT", limit_price=price)
        order_id = self._get_next_order_id()

        with self.lock:
            self.orders[order_id] = OrderInfo(
                order_id=order_id,
                symbol=symbol,
                action="BUY",
                quantity=quantity,
                order_type="LMT",
                limit_price=price
            )

        self.placeOrder(order_id, contract, order)
        print(f"Placed BUY LIMIT order {order_id}: {quantity} {symbol} @ ${price:.2f}")
        return order_id

    def sell_limit(self, symbol: str, quantity: int, price: float) -> int:
        """Place a limit sell order."""
        contract = self._create_stock_contract(symbol)
        order = self._create_order("SELL", quantity, "LMT", limit_price=price)
        order_id = self._get_next_order_id()

        with self.lock:
            self.orders[order_id] = OrderInfo(
                order_id=order_id,
                symbol=symbol,
                action="SELL",
                quantity=quantity,
                order_type="LMT",
                limit_price=price
            )

        self.placeOrder(order_id, contract, order)
        print(f"Placed SELL LIMIT order {order_id}: {quantity} {symbol} @ ${price:.2f}")
        return order_id

    def buy_stop(self, symbol: str, quantity: int, stop_price: float) -> int:
        """Place a stop buy order."""
        contract = self._create_stock_contract(symbol)
        order = self._create_order("BUY", quantity, "STP", stop_price=stop_price)
        order_id = self._get_next_order_id()

        with self.lock:
            self.orders[order_id] = OrderInfo(
                order_id=order_id,
                symbol=symbol,
                action="BUY",
                quantity=quantity,
                order_type="STP",
                stop_price=stop_price
            )

        self.placeOrder(order_id, contract, order)
        print(f"Placed BUY STOP order {order_id}: {quantity} {symbol} @ ${stop_price:.2f}")
        return order_id

    def sell_stop(self, symbol: str, quantity: int, stop_price: float) -> int:
        """Place a stop sell order (for stop loss)."""
        contract = self._create_stock_contract(symbol)
        order = self._create_order("SELL", quantity, "STP", stop_price=stop_price)
        order_id = self._get_next_order_id()

        with self.lock:
            self.orders[order_id] = OrderInfo(
                order_id=order_id,
                symbol=symbol,
                action="SELL",
                quantity=quantity,
                order_type="STP",
                stop_price=stop_price
            )

        self.placeOrder(order_id, contract, order)
        print(f"Placed SELL STOP order {order_id}: {quantity} {symbol} @ ${stop_price:.2f}")
        return order_id

    def sell_trailing_stop(self, symbol: str, quantity: int, trailing_percent: float = TRAILING_STOP_PERCENT) -> int:
        """Place a trailing stop sell order."""
        contract = self._create_stock_contract(symbol)
        order = self._create_order("SELL", quantity, "TRAIL", trailing_percent=trailing_percent * 100)
        order_id = self._get_next_order_id()

        with self.lock:
            self.orders[order_id] = OrderInfo(
                order_id=order_id,
                symbol=symbol,
                action="SELL",
                quantity=quantity,
                order_type="TRAIL"
            )

        self.placeOrder(order_id, contract, order)
        print(f"Placed TRAILING STOP order {order_id}: {quantity} {symbol} @ {trailing_percent*100:.1f}%")
        return order_id

    def bracket_order(
        self,
        symbol: str,
        quantity: int,
        entry_price: float,
        take_profit_price: float,
        stop_loss_price: float
    ) -> tuple:
        """
        Place a bracket order (entry + take profit + stop loss).

        Returns:
            Tuple of (parent_id, take_profit_id, stop_loss_id)
        """
        contract = self._create_stock_contract(symbol)

        # Parent order (entry)
        parent_id = self._get_next_order_id()
        parent = Order()
        parent.orderId = parent_id
        parent.action = "BUY"
        parent.totalQuantity = quantity
        parent.orderType = "LMT"
        parent.lmtPrice = entry_price
        parent.transmit = False
        parent.eTradeOnly = ""
        parent.firmQuoteOnly = ""

        # Take profit order
        tp_id = self._get_next_order_id()
        take_profit = Order()
        take_profit.orderId = tp_id
        take_profit.action = "SELL"
        take_profit.totalQuantity = quantity
        take_profit.orderType = "LMT"
        take_profit.lmtPrice = take_profit_price
        take_profit.parentId = parent_id
        take_profit.transmit = False
        take_profit.eTradeOnly = ""
        take_profit.firmQuoteOnly = ""

        # Stop loss order
        sl_id = self._get_next_order_id()
        stop_loss = Order()
        stop_loss.orderId = sl_id
        stop_loss.action = "SELL"
        stop_loss.totalQuantity = quantity
        stop_loss.orderType = "STP"
        stop_loss.auxPrice = stop_loss_price
        stop_loss.parentId = parent_id
        stop_loss.transmit = True  # Transmit all orders
        stop_loss.eTradeOnly = ""
        stop_loss.firmQuoteOnly = ""

        # Place all orders
        self.placeOrder(parent_id, contract, parent)
        self.placeOrder(tp_id, contract, take_profit)
        self.placeOrder(sl_id, contract, stop_loss)

        print(f"Placed BRACKET order for {quantity} {symbol}:")
        print(f"  Entry: ${entry_price:.2f}")
        print(f"  Take Profit: ${take_profit_price:.2f}")
        print(f"  Stop Loss: ${stop_loss_price:.2f}")

        return (parent_id, tp_id, sl_id)

    # =========================================================================
    # Order Management
    # =========================================================================

    def cancel_order_by_id(self, order_id: int):
        """Cancel an order by its ID."""
        self.cancelOrder(order_id, "")
        print(f"Cancel request sent for order {order_id}")

    def cancel_all_orders(self):
        """Cancel all open orders."""
        self.reqGlobalCancel()
        print("Global cancel request sent")

    def get_order(self, order_id: int) -> Optional[OrderInfo]:
        """Get order info by ID."""
        with self.lock:
            return self.orders.get(order_id)

    def get_open_orders(self) -> List[OrderInfo]:
        """Get all open orders."""
        with self.lock:
            return [o for o in self.orders.values()
                    if o.status not in ["Filled", "Cancelled", "Inactive"]]

    # =========================================================================
    # Position Management
    # =========================================================================

    def _request_positions(self):
        """Request current positions."""
        self.reqPositions()

    def get_position(self, symbol: str) -> Optional[Position]:
        """Get position for a symbol."""
        with self.lock:
            return self.positions.get(symbol)

    def get_all_positions(self) -> Dict[str, Position]:
        """Get all positions."""
        with self.lock:
            return self.positions.copy()

    def has_position(self, symbol: str) -> bool:
        """Check if we have a position in a symbol."""
        with self.lock:
            return symbol in self.positions and self.positions[symbol].quantity != 0

    def get_position_size(self, symbol: str) -> float:
        """Get position size for a symbol (0 if no position)."""
        with self.lock:
            if symbol in self.positions:
                return self.positions[symbol].quantity
            return 0

    # =========================================================================
    # Account Methods
    # =========================================================================

    def request_account_summary(self):
        """Request account summary."""
        self.reqAccountSummary(
            1, "All",
            "NetLiquidation,TotalCashValue,BuyingPower,GrossPositionValue"
        )

    def get_account_value(self, key: str) -> Optional[str]:
        """Get account value by key."""
        with self.lock:
            return self.account_summary.get(key)

    def get_buying_power(self) -> float:
        """Get current buying power."""
        bp = self.get_account_value("BuyingPower")
        return float(bp) if bp else 0.0

    def get_net_liquidation(self) -> float:
        """Get net liquidation value."""
        nl = self.get_account_value("NetLiquidation")
        return float(nl) if nl else 0.0


# Singleton instance
_executor: Optional[IBExecutor] = None


def get_executor() -> IBExecutor:
    """Get or create the singleton executor."""
    global _executor
    if _executor is None:
        _executor = IBExecutor()
    return _executor


def connect_and_run(
    host: str = IB_HOST,
    port: int = IB_PORT,
    client_id: int = IB_CLIENT_ID
) -> bool:
    """Connect the executor."""
    return get_executor().connect_and_run(host, port, client_id)


def disconnect():
    """Disconnect the executor."""
    get_executor().disconnect_and_stop()


# Convenience functions
def buy_market(symbol: str, quantity: int) -> int:
    return get_executor().buy_market(symbol, quantity)

def sell_market(symbol: str, quantity: int) -> int:
    return get_executor().sell_market(symbol, quantity)

def buy_limit(symbol: str, quantity: int, price: float) -> int:
    return get_executor().buy_limit(symbol, quantity, price)

def sell_limit(symbol: str, quantity: int, price: float) -> int:
    return get_executor().sell_limit(symbol, quantity, price)

def buy_stop(symbol: str, quantity: int, stop_price: float) -> int:
    return get_executor().buy_stop(symbol, quantity, stop_price)

def sell_stop(symbol: str, quantity: int, stop_price: float) -> int:
    return get_executor().sell_stop(symbol, quantity, stop_price)

def cancel_order_by_id(order_id: int):
    get_executor().cancel_order_by_id(order_id)

def cancel_all_orders():
    get_executor().cancel_all_orders()

def get_position(symbol: str) -> Optional[Position]:
    return get_executor().get_position(symbol)

def get_all_positions() -> Dict[str, Position]:
    return get_executor().get_all_positions()

def request_account_summary():
    get_executor().request_account_summary()


if __name__ == "__main__":
    # Test the executor
    print("Testing IB Executor")
    print("=" * 50)

    executor = IBExecutor()

    if executor.connect_and_run():
        print("\nConnection successful!")

        # Request account info
        print("\nRequesting account summary...")
        executor.request_account_summary()
        time.sleep(2)

        # Show positions
        print("\nCurrent positions:")
        positions = executor.get_all_positions()
        if positions:
            for symbol, pos in positions.items():
                print(f"  {symbol}: {pos.quantity} shares @ ${pos.avg_cost:.2f}")
        else:
            print("  No positions")

        # Disconnect
        print("\nDisconnecting...")
        executor.disconnect_and_stop()
    else:
        print("Failed to connect to IB Gateway")
        print("Make sure IB Gateway is running and API is enabled")

    print("\nTest complete!")
