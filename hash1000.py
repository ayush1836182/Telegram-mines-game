import logging
import random
from telegram import (
    Update, 
    InlineKeyboardMarkup, 
    InlineKeyboardButton, 
    ReplyKeyboardMarkup,
    KeyboardButton,
    LabeledPrice
)
from telegram.ext import (
    Application,
    CommandHandler, 
    MessageHandler, 
    CallbackQueryHandler,
    PreCheckoutQueryHandler,
    ContextTypes, 
    filters
)

# ------------------------------------------------------
#                 BOT CONFIGURATION
# ------------------------------------------------------

BOT_TOKEN = "8593024442:AAGfSD2RELxs2ZWGQ0pkSbtcsToFVvazFR4"
ADMIN_ID = 7785024382 # Set your admin Telegram ID here (e.g., 123456789)

PROVIDER_TOKEN = ""  # For Telegram Stars, this can be empty
CURRENCY = "XTR"  # Telegram Stars currency

REFERRAL_BONUS = 5  # Stars per referral
START_STARS = 0  # Starting stars (0, users must deposit or get referrals)
MIN_WITHDRAWAL = 100  # Minimum withdrawal amount (CHANGED TO 100)

DEFAULT_DEPOSIT_PACKS = [10, 50, 100, 200, 500, 1000]  # Default stars packs
MINES_OPTIONS = [3, 5, 7, 10, 15]  # Number of mines options

GRID_SIZE = 5
TOTAL_TILES = GRID_SIZE * GRID_SIZE
HOUSE_EDGE = 0.01

logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

USERS = {}  # store user data
REFERRALS = {}  # store referral data: {referrer_id: [referred_ids]}

# ------------------------------------------------------
#                 USER MANAGEMENT
# ------------------------------------------------------

def get_user(uid):
    if uid not in USERS:
        USERS[uid] = {
            "stars": START_STARS,  # Real stars from Telegram
            "game": None,
            "awaiting_bet": False,
            "awaiting_mines": False,
            "awaiting_withdrawal": False,
            "awaiting_custom_deposit": False,
            "current_bet": 0,
            "referral_code": str(uid),  # Use user ID as referral code
            "referred_by": None,  # Who referred this user
            "stats": {
                "games": 0,
                "won": 0,
                "lost": 0,
                "total_won": 0,
                "total_lost": 0,
            }
        }
        REFERRALS[uid] = []  # Initialize empty referral list
    return USERS[uid]

def main_menu():
    return ReplyKeyboardMarkup(
        [
            [KeyboardButton("💰 Deposit "), KeyboardButton("📤 Withdraw ")],
            [KeyboardButton("🎮 Play"), KeyboardButton("👤 Profile")],
            [KeyboardButton("📊 Stats"), KeyboardButton("🤝 Refer")]
        ],
        resize_keyboard=True
    )

def deposit_menu():
    buttons = []
    row = []
    for amount in DEFAULT_DEPOSIT_PACKS:
        row.append(InlineKeyboardButton(f"⭐ {amount}", callback_data=f"deposit:{amount}"))
        if len(row) == 3:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    
    buttons.append([InlineKeyboardButton("💎 Custom Amount", callback_data="custom_deposit")])
    buttons.append([InlineKeyboardButton("❌ Cancel", callback_data="cancel_deposit")])
    
    return InlineKeyboardMarkup(buttons)

def mines_selection_menu():
    buttons = []
    row = []
    for mines in MINES_OPTIONS:
        row.append(InlineKeyboardButton(f"{mines} Mines", callback_data=f"mines:{mines}"))
        if len(row) == 3:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    
    buttons.append([InlineKeyboardButton("❌ Cancel", callback_data="cancel_mines")])
    
    return InlineKeyboardMarkup(buttons)

# ------------------------------------------------------
#                        GAME LOGIC
# ------------------------------------------------------

def new_board(mines):
    arr = list(range(TOTAL_TILES))
    random.shuffle(arr)
    return set(arr[:mines])

def calc_multiplier(opened, mines):
    if opened <= 0:
        return 1.0
    safe_total = TOTAL_TILES - mines
    prob = 1.0
    s = safe_total
    t = TOTAL_TILES
    for _ in range(opened):
        prob *= s / t
        s -= 1
        t -= 1
    if prob <= 0:
        return 1.0
    return round((1/prob) * (1-HOUSE_EDGE), 2)

def game_board(g):
    grid = []
    for r in range(GRID_SIZE):
        row = []
        for c in range(GRID_SIZE):
            i = r*GRID_SIZE + c
            if g["exploded"] and i in g["mines"]:
                emoji = "💣"
            elif i in g["opened"]:
                emoji = "💎"
            else:
                emoji = "🟦"
            row.append(InlineKeyboardButton(emoji, callback_data=f"open:{i}"))
        grid.append(row)

    grid.append([
        InlineKeyboardButton("💰 Cashout ⭐", callback_data="cashout"),
        InlineKeyboardButton("🚪 Leave", callback_data="leave"),
    ])

    return InlineKeyboardMarkup(grid)

def game_text(u):
    g = u["game"]
    opened = len(g["opened"])
    m = calc_multiplier(opened, g["mines_count"])
    potential = g["bet"] * m

    status = (
        "💥 <b>You hit a mine!</b>" if g["exploded"]
        else "Tap a tile or Cashout"
    )

    return (
        f"🎮 <b>Mines Game</b>\n"
        f"⭐ Stars: <b>{u['stars']:.2f}</b>\n\n"
        f"Bet: <b>{g['bet']} ⭐</b>\n"
        f"Mines: <b>{g['mines_count']}</b>\n"
        f"Opened: <b>{opened}</b>\n"
        f"Multiplier: <b>x{m}</b>\n"
        f"Potential Cashout: <b>{potential:.2f} ⭐</b>\n\n"
        f"{status}"
    )

# ------------------------------------------------------
#                COMMAND HANDLERS
# ------------------------------------------------------

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    u = get_user(uid)
    
    # Check for referral parameter
    if context.args:
        referrer_id = context.args[0]
        try:
            referrer_id = int(referrer_id)
            # If user is not referred yet and referrer is not themselves
            if not u["referred_by"] and referrer_id != uid and referrer_id in USERS:
                u["referred_by"] = referrer_id
                REFERRALS[referrer_id].append(uid)
                
                # Add bonus to referrer
                USERS[referrer_id]["stars"] += REFERRAL_BONUS
                
                # Add bonus to new user
                u["stars"] += REFERRAL_BONUS
                
                await update.message.reply_html(
                    f"🎉 <b>Referral bonus received!</b>\n"
                    f"Both you and your referrer got <b>{REFERRAL_BONUS} ⭐</b>!"
                )
        except ValueError:
            pass
    
    await update.message.reply_html(
        "👋 <b>Welcome to Mines Game ⭐</b>\n\n"
        f"Your Stars: <b>{u['stars']} ⭐</b>\n"
        f"Referral Code: <code>{u['referral_code']}</code>\n\n"
        f"Invite friends with your code and get <b>{REFERRAL_BONUS} ⭐</b> each!",
        reply_markup=main_menu()
    )

async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    uid = update.effective_user.id
    u = get_user(uid)

    if text == "💰 Deposit ⭐":
        await show_deposit_menu(update, context)
        return

    if text == "📤 Withdraw ⭐":
        # Check if user has minimum withdrawal amount
        if u["stars"] < MIN_WITHDRAWAL:
            await update.message.reply_html(
                f"❌ <b>Insufficient funds for withdrawal!</b>\n\n"
                f"Minimum withdrawal: <b>{MIN_WITHDRAWAL} ⭐</b>\n"
                f"Your balance: <b>{u['stars']} ⭐</b>\n\n"
                f"You need at least <b>{MIN_WITHDRAWAL - u['stars']}</b> more stars to withdraw.",
                reply_markup=main_menu()
            )
            return
        
        # Ask for withdrawal amount
        u["awaiting_withdrawal"] = True
        await update.message.reply_html(
            f"📤 <b>Withdrawal Request ⭐</b>\n\n"
            f"💰 Your balance: <b>{u['stars']} ⭐</b>\n"
            f"📝 Minimum withdrawal: <b>{MIN_WITHDRAWAL} ⭐</b>\n"
            f"💎 1 star = 1 Telegram Star\n\n"
            f"<b>Enter the amount of stars you want to withdraw:</b>"
        )
        return

    if text == "👤 Profile":
        referred_count = len(REFERRALS.get(uid, []))
        referral_earnings = referred_count * REFERRAL_BONUS
        
        await update.message.reply_html(
            "<b>Your Profile ⭐</b>\n\n"
            f"💰 Stars: <b>{u['stars']:.2f} ⭐</b>\n"
            f"🤝 Referrals: <b>{referred_count}</b>\n"
            f"🎁 Referral Earnings: <b>{referral_earnings} ⭐</b>\n"
            f"🔗 Your Code: <code>{u['referral_code']}</code>\n"
            f"👤 Referred by: <b>{'Yes' if u['referred_by'] else 'No'}</b>",
            reply_markup=main_menu()
        )
        return

    if text == "📊 Stats":
        win_rate = (u['stats']['won'] / u['stats']['games'] * 100) if u['stats']['games'] > 0 else 0
        
        await update.message.reply_html(
            "<b>Your Game Stats ⭐</b>\n\n"
            f"🎮 Games Played: <b>{u['stats']['games']}</b>\n"
            f"✅ Games Won: <b>{u['stats']['won']}</b>\n"
            f"❌ Games Lost: <b>{u['stats']['lost']}</b>\n"
            f"📊 Win Rate: <b>{win_rate:.1f}%</b>\n"
            f"💰 Total Won: <b>{u['stats']['total_won']:.2f} ⭐</b>\n"
            f"💸 Total Lost: <b>{u['stats']['total_lost']:.2f} ⭐</b>",
            reply_markup=main_menu()
        )
        return

    if text == "🤝 Refer":
        referred_count = len(REFERRALS.get(uid, []))
        bot_username = (await context.bot.get_me()).username
        referral_link = f"https://t.me/{bot_username}?start={uid}"
        
        await update.message.reply_html(
            "🤝 <b>Refer & Earn ⭐</b>\n\n"
            f"💰 Get <b>{REFERRAL_BONUS} ⭐</b> for each referral\n"
            f"👥 Your referrals: <b>{referred_count}</b>\n"
            f"🎁 Total earned: <b>{referred_count * REFERRAL_BONUS} ⭐</b>\n\n"
            f"🔗 <b>Your referral link:</b>\n"
            f"<code>{referral_link}</code>\n\n"
            f"📱 Share this link with friends!",
            reply_markup=main_menu()
        )
        return

    if text == "🎮 Play":
        if u["stars"] < 1:
            await update.message.reply_text(
                "You need stars to play!\n"
                "💰 Deposit ⭐ or 🤝 Get referrals to earn stars."
            )
            return

        u["awaiting_bet"] = True
        await update.message.reply_html(
            "🎮 Enter your <b>bet amount</b> (stars):\n"
            f"Your balance: <b>{u['stars']} ⭐</b>"
        )
        return

    # Custom deposit amount input
    if u.get("awaiting_custom_deposit"):
        try:
            custom_amount = int(text)
        except:
            await update.message.reply_text("❌ Please enter a valid number (minimum 10).")
            u["awaiting_custom_deposit"] = False
            return

        if custom_amount < 10:
            await update.message.reply_text("❌ Minimum deposit is 10 ⭐")
            u["awaiting_custom_deposit"] = False
            return
        
        if custom_amount > 10000:
            await update.message.reply_text("❌ Maximum deposit is 10,000 ⭐")
            u["awaiting_custom_deposit"] = False
            return

        # Create invoice for custom amount
        try:
            await update.message.reply_invoice(
                title="Deposit Stars ⭐",
                description=f"Add {custom_amount} stars to your account",
                payload=f"deposit_custom_{custom_amount}_{uid}",
                provider_token=PROVIDER_TOKEN,
                currency=CURRENCY,
                prices=[LabeledPrice("Stars ⭐", custom_amount)],
                need_name=False,
                need_phone_number=False,
                need_email=False,
                need_shipping_address=False,
                is_flexible=False,
                start_parameter=f"deposit_{custom_amount}",
                protect_content=False
            )
            logger.info(f"Created invoice for custom deposit: {custom_amount} stars for user {uid}")
        except Exception as e:
            logger.error(f"Failed to create invoice: {e}")
            await update.message.reply_text("❌ Failed to create payment. Please try again.")
        
        u["awaiting_custom_deposit"] = False
        return

    # Withdrawal amount input
    if u.get("awaiting_withdrawal"):
        try:
            withdraw_amount = float(text)
        except:
            await update.message.reply_text("❌ Please enter a valid number.")
            u["awaiting_withdrawal"] = False
            return

        # Validate withdrawal amount
        if withdraw_amount < MIN_WITHDRAWAL:
            await update.message.reply_html(
                f"❌ <b>Withdrawal amount too low!</b>\n"
                f"Minimum withdrawal is <b>{MIN_WITHDRAWAL} ⭐</b>."
            )
            u["awaiting_withdrawal"] = False
            return
        
        if withdraw_amount > u["stars"]:
            await update.message.reply_html(
                f"❌ <b>Insufficient balance!</b>\n"
                f"You only have <b>{u['stars']} ⭐</b>."
            )
            u["awaiting_withdrawal"] = False
            return

        # Process withdrawal
        u["stars"] -= withdraw_amount
        u["awaiting_withdrawal"] = False
        
        # Notify user
        await update.message.reply_html(
            f"✅ <b>Withdrawal Request Submitted! ⭐</b>\n\n"
            f"📤 Amount: <b>{withdraw_amount} ⭐</b>\n"
            f"💰 New Balance: <b>{u['stars']} ⭐</b>\n"
            f"⏰ Status: <b>Processing</b>\n\n"
            f"⏳ Your withdrawal is being processed and will be completed within <b>48 hours</b>.\n"
            f"Thank you for your patience!",
            reply_markup=main_menu()
        )
        
        # Notify admin if ADMIN_ID is set
        if ADMIN_ID:
            try:
                user = update.effective_user
                username = f"@{user.username}" if user.username else "No username"
                admin_message = (
                    f"🚨 <b>NEW WITHDRAWAL REQUEST ⭐</b> 🚨\n\n"
                    f"👤 User: {user.full_name} ({username})\n"
                    f"🆔 ID: {uid}\n"
                    f"💰 Amount: {withdraw_amount} ⭐\n"
                    f"📊 Balance After: {u['stars']} ⭐\n"
                    f"⏰ Request Time: {update.message.date}\n\n"
                    f"⚠️ Please process this withdrawal within 48 hours."
                )
                await context.bot.send_message(
                    chat_id=ADMIN_ID,
                    text=admin_message,
                    parse_mode="HTML"
                )
                logger.info(f"Sent withdrawal notification to admin for user {uid}")
            except Exception as e:
                logger.error(f"Failed to notify admin: {e}")
        
        return

    # Bet input
    if u.get("awaiting_bet"):
        try:
            bet = float(text)
        except:
            await update.message.reply_text("❌ Enter a valid number.")
            return

        if bet < 1:
            await update.message.reply_text("Bet must be ≥ 1 star.")
            return
        if bet > u["stars"]:
            await update.message.reply_text(
                f"You only have {u['stars']} ⭐. Bet less or deposit more."
            )
            return

        # Store bet and ask for mines selection
        u["current_bet"] = bet
        u["awaiting_bet"] = False
        u["awaiting_mines"] = True
        
        await update.message.reply_text(
            f"✅ Bet set: {bet} ⭐\n"
            "Now select number of mines:",
            reply_markup=mines_selection_menu()
        )
        return

# ------------------------------------------------------
#              DEPOSIT FUNCTIONS (FIXED)
# ------------------------------------------------------

async def show_deposit_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        await update.message.reply_html(
            "<b>💰 Deposit Stars ⭐</b>\n\n"
            "Add Telegram Stars to your account\n"
            "1 Telegram Star = 1 Game Star ⭐\n\n"
            "<b>Choose an amount or use custom:</b>",
            reply_markup=deposit_menu()
        )
        logger.info(f"Showing deposit menu for user {update.effective_user.id}")
    except Exception as e:
        logger.error(f"Error showing deposit menu: {e}")
        await update.message.reply_text("❌ Error loading deposit menu. Please try again.")

async def deposit_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    uid = query.from_user.id
    u = get_user(uid)
    
    if query.data == "cancel_deposit":
        await query.message.edit_text("✅ Deposit cancelled.")
        return
    
    if query.data == "custom_deposit":
        u["awaiting_custom_deposit"] = True
        await query.message.edit_text(
            "💎 <b>Custom Deposit Amount</b>\n\n"
            "Enter the amount of stars you want to deposit:\n"
            "✅ Minimum: 10 ⭐\n"
            "✅ Maximum: 10,000 ⭐\n\n"
            "<b>Please type the amount:</b>",
            parse_mode="HTML"
        )
        logger.info(f"User {uid} selected custom deposit")
        return
    
    if query.data.startswith("deposit:"):
        try:
            amount = int(query.data.split(":")[1])
            logger.info(f"User {uid} selected deposit amount: {amount}")
            
            # Create invoice
            invoice_msg = await query.message.reply_invoice(
                title="Deposit Stars ⭐",
                description=f"Add {amount} stars to your account",
                payload=f"deposit_{amount}_{uid}",
                provider_token=PROVIDER_TOKEN,
                currency=CURRENCY,
                prices=[LabeledPrice("Stars ⭐", amount)],
                need_name=False,
                need_phone_number=False,
                need_email=False,
                need_shipping_address=False,
                is_flexible=False,
                start_parameter=f"deposit_{amount}",
                protect_content=False
            )
            logger.info(f"Invoice created for user {uid}, amount: {amount}")
        except Exception as e:
            logger.error(f"Failed to create deposit invoice for user {uid}: {e}")
            await query.message.reply_text("❌ Failed to create payment. Please try again.")

async def precheckout_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.pre_checkout_query
    logger.info(f"Pre-checkout query received from user {query.from_user.id}: {query.payload}")
    await query.answer(ok=True)

async def successful_payment_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        uid = update.effective_user.id
        u = get_user(uid)

        payment = update.message.successful_payment
        logger.info(f"Payment successful for user {uid}: {payment.payload}, Amount: {payment.total_amount}")
        
        # Add stars to user's account
        amount = payment.total_amount
        u["stars"] += amount

        await update.message.reply_html(
            "🎉 <b>Payment Successful! ⭐</b>\n\n"
            f"✅ Added: <b>{amount} ⭐</b> to your account\n"
            f"💰 New Balance: <b>{u['stars']} ⭐</b>\n\n"
            "You can now play games or withdraw your stars!",
            reply_markup=main_menu()
        )
        logger.info(f"Updated balance for user {uid}: {u['stars']} stars")
    except Exception as e:
        logger.error(f"Error processing successful payment: {e}")
        await update.message.reply_text("❌ Error processing payment. Please contact support.")

# ------------------------------------------------------
#                 GAME CALLBACK HANDLER
# ------------------------------------------------------

async def game_callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    uid = query.from_user.id
    u = get_user(uid)

    # Handle mines selection
    if query.data.startswith("mines:"):
        if not u.get("awaiting_mines"):
            await query.message.edit_text("❌ Mines selection expired. Start a new game.")
            return
        
        mines = int(query.data.split(":")[1])
        bet = u["current_bet"]
        
        # Deduct bet and start game
        u["stars"] -= bet
        u["game"] = {
            "bet": bet,
            "mines_count": mines,
            "mines": new_board(mines),
            "opened": set(),
            "exploded": False,
        }
        u["awaiting_mines"] = False
        u["current_bet"] = 0
        
        await query.message.edit_text(
            game_text(u),
            reply_markup=game_board(u["game"]),
            parse_mode="HTML"
        )
        return
    
    if query.data == "cancel_mines":
        u["awaiting_mines"] = False
        u["current_bet"] = 0
        await query.message.edit_text("✅ Game setup cancelled. You can start a new game from the menu.")
        return

    # Handle game actions
    g = u.get("game")
    if not g:
        await query.message.edit_text("❌ No active game. Please start a new game from the menu.")
        return

    if query.data.startswith("open:"):
        idx = int(query.data.split(":")[1])

        if g["exploded"]:
            await query.message.edit_text("💥 Game over. Press Play to try again.")
            u["game"] = None
            return

        if idx in g["opened"]:
            return

        if idx in g["mines"]:
            g["exploded"] = True
            u["stats"]["games"] += 1
            u["stats"]["lost"] += 1
            u["stats"]["total_lost"] += g["bet"]
            
            await query.message.edit_text(
                game_text(u),
                reply_markup=game_board(g),
                parse_mode="HTML"
            )
            u["game"] = None
            return
        else:
            g["opened"].add(idx)
            await query.message.edit_text(
                game_text(u),
                reply_markup=game_board(g),
                parse_mode="HTML"
            )
            return

    elif query.data == "cashout":
        opened = len(g["opened"])

        if opened == 0:
            # refund
            u["stars"] += g["bet"]
            await query.message.edit_text(
                "✅ Refunded bet (no tiles opened).",
                parse_mode="HTML"
            )
            u["game"] = None
            return

        m = calc_multiplier(opened, g["mines_count"])
        win = g["bet"] * m
        u["stars"] += win

        u["stats"]["games"] += 1
        u["stats"]["won"] += 1
        u["stats"]["total_won"] += win

        await query.message.edit_text(
            f"💰 <b>CASHOUT SUCCESSFUL! x{m} ⭐</b>\n"
            f"✅ You won <b>{win:.2f} ⭐</b>\n"
            f"💰 New Balance: <b>{u['stars']:.2f} ⭐</b>",
            parse_mode="HTML"
        )
        u["game"] = None
        return

    elif query.data == "leave":
        await query.message.edit_text(
            f"🚪 Round ended. Lost bet: {g['bet']} ⭐",
            parse_mode="HTML"
        )
        u["stats"]["games"] += 1
        u["stats"]["lost"] += 1
        u["stats"]["total_lost"] += g["bet"]
        u["game"] = None
        return

# ------------------------------------------------------
#                     MAIN
# ------------------------------------------------------

def main():
    try:
        # Create application
        application = Application.builder().token(BOT_TOKEN).build()

        # Add handlers
        application.add_handler(CommandHandler("start", start))
        application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
        
        # Separate callback handlers for deposit and game
        application.add_handler(CallbackQueryHandler(deposit_callback, pattern="^(deposit:|custom_deposit|cancel_deposit)$"))
        application.add_handler(CallbackQueryHandler(game_callback_handler, pattern="^(mines:|open:|cashout|leave|cancel_mines)$"))
        
        # Payment handlers
        application.add_handler(PreCheckoutQueryHandler(precheckout_callback))
        application.add_handler(MessageHandler(filters.SUCCESSFUL_PAYMENT, successful_payment_callback))

        # Start the bot
        logger.info("=" * 50)
        logger.info("🚀 Mines Game Bot is starting...")
        logger.info(f"💰 Minimum withdrawal: {MIN_WITHDRAWAL} stars")
        logger.info(f"⭐ Default deposit packs: {DEFAULT_DEPOSIT_PACKS}")
        logger.info("=" * 50)
        
        application.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=True)
    except Exception as e:
        logger.error(f"Failed to start bot: {e}")

if __name__ == "__main__":
    main()