"""
Interactive Brokers Paper Trading Starter Script
Connects to IB Gateway and demonstrates:
- Connection handling
- Requesting account info
- Requesting market data
- Placing orders
"""

from ibapi.client import EClient
from ibapi.wrapper import EWrapper
from ibapi.contract import Contract
from ibapi.order import Order
import threading
import time


class IBPaperTrading(EWrapper, EClient):
    def __init__(self):
        EClient.__init__(self, self)
        self.next_order_id = None
        self.connected = False
        
    # ============== Connection Callbacks ==============
    
    def nextValidId(self, orderId):
        """Called when connected - provides the next valid order ID"""
        self.next_order_id = orderId
        self.connected = True
        print(f"✅ Connected to IB Gateway!")
        print(f"   Next valid order ID: {orderId}")
    
    def connectionClosed(self):
        print("❌ Connection closed")
        self.connected = False
    
    # ============== Error Handling ==============
    
    def error(self, reqId, errorTime, errorCode, errorString, advancedOrderRejectJson=""):
        # Filter out non-critical "errors" (actually info messages)
        if errorCode in [2104, 2106, 2158]:  # Market data farm messages
            print(f"ℹ️  Info {errorCode}: {errorString}")
        elif errorCode == 2176:  # User market data limit
            print(f"ℹ️  {errorString}")
        else:
            print(f"⚠️  Error {errorCode}: {errorString}")
    
    # ============== Account Callbacks ==============
    
    def accountSummary(self, reqId, account, tag, value, currency):
        print(f"   {tag}: {value} {currency}")
    
    def accountSummaryEnd(self, reqId):
        print("   --- Account Summary End ---")
    
    # ============== Market Data Callbacks ==============
    
    def tickPrice(self, reqId, tickType, price, attrib):
        tick_types = {1: "Bid", 2: "Ask", 4: "Last", 6: "High", 7: "Low", 9: "Close"}
        tick_name = tick_types.get(tickType, f"Type {tickType}")
        if price > 0:  # Filter out invalid prices
            print(f"   {tick_name}: ${price:.2f}")
    
    def tickSize(self, reqId, tickType, size):
        pass  # Ignore size ticks for simplicity
    
    # ============== Order Callbacks ==============
    
    def orderStatus(self, orderId, status, filled, remaining, 
                    avgFillPrice, permId, parentId, lastFillPrice,
                    clientId, whyHeld, mktCapPrice):
        print(f"📋 Order {orderId} Status: {status}")
        print(f"   Filled: {filled}, Remaining: {remaining}, Avg Price: ${avgFillPrice:.2f}")
    
    def openOrder(self, orderId, contract, order, orderState):
        print(f"📝 Open Order: {orderId}")
        print(f"   {order.action} {order.totalQuantity} {contract.symbol} @ {order.orderType}")
        print(f"   Status: {orderState.status}")
    
    def execDetails(self, reqId, contract, execution):
        print(f"✅ Execution: {execution.side} {execution.shares} {contract.symbol}")
        print(f"   Price: ${execution.price:.2f}, Time: {execution.time}")


# ============== Helper Functions ==============

def create_stock_contract(symbol, exchange="SMART", currency="USD"):
    """Create a stock contract"""
    contract = Contract()
    contract.symbol = symbol
    contract.secType = "STK"
    contract.exchange = exchange
    contract.currency = currency
    return contract


def create_market_order(action, quantity):
    """Create a market order"""
    order = Order()
    order.action = action  # "BUY" or "SELL"
    order.totalQuantity = quantity
    order.orderType = "MKT"
    order.eTradeOnly = ""
    order.firmQuoteOnly = ""
    return order


def create_limit_order(action, quantity, limit_price):
    """Create a limit order"""
    order = Order()
    order.action = action  # "BUY" or "SELL"
    order.totalQuantity = quantity
    order.orderType = "LMT"
    order.lmtPrice = limit_price
    order.eTradeOnly = ""
    order.firmQuoteOnly = ""
    return order


# ============== Main Program ==============

def main():
    # Create the app
    app = IBPaperTrading()
    
    # Connect to IB Gateway Paper Trading (port 4002)
    print("\n🔌 Connecting to IB Gateway Paper Trading...")
    app.connect("127.0.0.1", 4002, clientId=1)
    
    # Start the message processing thread
    api_thread = threading.Thread(target=app.run, daemon=True)
    api_thread.start()
    
    # Wait for connection
    timeout = 10
    while not app.connected and timeout > 0:
        time.sleep(1)
        timeout -= 1
    
    if not app.connected:
        print("❌ Failed to connect. Make sure IB Gateway is running and API is enabled.")
        return
    
    time.sleep(1)  # Give it a moment to stabilize
    
    # ============== Demo: Account Summary ==============
    print("\n📊 Requesting Account Summary...")
    app.reqAccountSummary(1, "All", "NetLiquidation,TotalCashValue,BuyingPower")
    time.sleep(2)
    app.cancelAccountSummary(1)
    
    # ============== Demo: Market Data ==============
    print("\n📈 Requesting Market Data for AAPL...")
    aapl_contract = create_stock_contract("AAPL")
    """a app.reqMktData(2, aapl_contract, "", False, False, [])
    time.sleep(3)
    app.cancelMktData(2) """
    
    # ============== Demo: Place an Order ==============
    # UNCOMMENT THE LINES BELOW TO ACTUALLY PLACE AN ORDER
    # ⚠️ This will execute a real trade in your paper account!
    
    print("\n🛒 Placing Order: BUY 1 share of AAPL...")
    order = create_market_order("BUY", 1)
    app.placeOrder(app.next_order_id, aapl_contract, order)
    app.next_order_id += 1  # Increment for next order
    time.sleep(3)
    
    # ============== Demo: Limit Order (safer for testing) ==============
    # This limit order is set very low so it won't fill immediately
    
    # print("\n🛒 Placing Limit Order: BUY 1 AAPL @ $100...")
    # limit_order = create_limit_order("BUY", 1, 100.00)
    # app.placeOrder(app.next_order_id, aapl_contract, limit_order)
    # app.next_order_id += 1
    # time.sleep(3)
    
    # ============== Keep Running or Disconnect ==============
    print("\n✨ Demo complete! Disconnecting...")
    time.sleep(1)
    app.disconnect()


if __name__ == "__main__":
    main()
