from django.shortcuts import render

# Create your views here.
import stripe
from django.conf import settings
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from django.db import transaction
from decimal import Decimal
from mixapp.models import ShoppingCart, ShopProduct
from paymentapp.models import Payment, PaymentRetailerSplit, RetailerOrder

stripe.api_key = settings.STRIPE_SECRET_KEY
from django.views.decorators.csrf import csrf_exempt
from django.http import HttpResponse


class StandardResponseMixin:
    def success_response(self, data=None, message="Success", status_code=200):
        response = {"success": True, "statusCode": status_code, "message": message}
        if data is not None:
            response["data"] = data
        return Response(response, status=status_code)
    
    def error_response(self, message, status_code=400, data=None):
        response = {"success": False, "statusCode": status_code, "message": message}
        if data is not None:
            response["data"] = data
        return Response(response, status=status_code)



def _build_idempotency_key(request, user, products_data):
    """
    Client may send header `Idempotency-Key: <uuid>` (recommended).
    Otherwise derive one from user + cart + address with a 30s window (guards double-taps).
    """
    import hashlib, json, time
    header = (request.headers.get('Idempotency-Key') or '').strip()
    if header:
        return f"{user.id}:{header[:200]}"
    fingerprint = json.dumps({
        'p': sorted((int(p.get('shop_product_id', 0)), int(p.get('quantity', 0))) for p in products_data),
        'a': [str(request.data.get(k) or '') for k in
              ('address_label', 'full_address', 'area', 'postal_code', 'phone_number')],
    }, sort_keys=True)
    digest = hashlib.sha256(fingerprint.encode()).hexdigest()[:32]
    return f"{user.id}:auto:{digest}:{int(time.time() // 30)}"


def _replay_checkout(view, existing):
    """
    Return the response of an earlier identical request.
    Returns None when the old attempt is dead (failed/expired) so a fresh checkout may proceed.
    """
    if existing.status == 'completed':
        return view.error_response("This payment was already completed.", status_code=409,
                                   data={'payment_id': existing.id})
    if existing.status == 'failed' or not existing.checkout_session_id:
        existing.idempotency_key = None
        existing.save(update_fields=['idempotency_key'])
        return None
    try:
        session = stripe.checkout.Session.retrieve(existing.checkout_session_id)
    except stripe.error.StripeError:
        return None
    if session.status != 'open':
        existing.idempotency_key = None
        existing.save(update_fields=['idempotency_key'])
        return None

    products, subtotal = [], Decimal('0.00')
    for r in (existing.checkout_plan or {}).get('retailers', []):
        for p in r['products']:
            subtotal += Decimal(p['total'])
            products.append({'id': p['product_id'], 'name': p['name'], 'quantity': p['quantity'],
                             'price': p['price'], 'subtotal': p['total']})
    addr = existing.delivery_address
    return view.success_response(
        data={
            'checkout_url': session.url,
            'session_id': session.id,
            'payment_id': existing.id,
            'idempotent_replay': True,
            'products': products,
            'delivery_address': {'id': getattr(addr, 'id', None),
                                 'address_label': getattr(addr, 'address_label', None),
                                 'full_address': getattr(addr, 'full_address', None)},
            'summary': {'subtotal': str(subtotal), 'delivery_charge': str(existing.delivery_charge),
                        'total': str(existing.total_amount)},
        },
        message="Checkout session already created (duplicate request ignored)",
        status_code=200,
    )

# REPLACE CreateCheckoutSessionView with this

class CreateCheckoutSessionView(StandardResponseMixin, APIView):
    """Create delivery address and checkout session in one request"""
    permission_classes = [IsAuthenticated]
    
    @transaction.atomic
    def post(self, request):
        """
        Combined: Create address + checkout
        
        Request body:
        - address_label: "Home" / "Office" / "Salon"
        - full_address: Full address text
        - area: Area name
        - postal_code: Postal code
        - phone_number: Phone number
        - is_default: true/false (optional)
        """
        user = request.user

        # ✅ Step 1: Validate products from request
        products_data = request.data.get('products', [])
        if not products_data:
            return self.error_response("Products list is required", status_code=400)

        # ✅ Idempotency: same key => same checkout (no duplicate payment / Stripe session / address)
        idem_key = _build_idempotency_key(request, user, products_data)
        existing = Payment.objects.filter(idempotency_key=idem_key).first()
        if existing:
            replay = _replay_checkout(self, existing)
            if replay is not None:
                return replay
        
        # Step 1: Create/Get delivery address
        from retailerapp.models import CustomerDeliveryAddress
        from retailerapp.serializers import CustomerDeliveryAddressSerializer
        
        address_data = {
            'address_label': request.data.get('address_label'),
            'full_address': request.data.get('full_address'),
            'area': request.data.get('area'),
            'postal_code': request.data.get('postal_code'),
            'phone_number': request.data.get('phone_number'),
            'is_default': request.data.get('is_default', False)
        }
        
        # Validate address
        address_serializer = CustomerDeliveryAddressSerializer(
            data=address_data,
            context={'request': request}
        )
        
        if not address_serializer.is_valid():
            return self.error_response(
                "Invalid address data",
                status_code=400,
                data=address_serializer.errors
            )
        
        # Create address
        delivery_address = address_serializer.save()
        
        '''
        # Step 2: Get cart items
        cart_items = ShoppingCart.objects.filter(user=user).select_related(
            'shop_product__retailer'
        )
        
        if not cart_items.exists():
            delivery_address.delete()  # Rollback address
            return self.error_response("Cart is empty", status_code=400)
        
        '''
        # ✅ Step 3: Fetch products and validate
        product_ids = [p['shop_product_id'] for p in products_data]
        products = ShopProduct.objects.filter(
            id__in=product_ids
        ).select_related('retailer')
        
        '''
        if products.count() != len(product_ids):
            delivery_address.delete()
            return self.error_response("Some products not found", status_code=400)
        '''

        
        # ✅ Step 4: Build product map with quantities
        product_quantity_map = {p['shop_product_id']: p['quantity'] for p in products_data}

        # ✅ NEW: Validate stock availability BEFORE processing
        for product in products:
            requested_quantity = product_quantity_map.get(product.id, 0)
            
            if requested_quantity == 0:
                delivery_address.delete()
                return self.error_response(
                    f"Quantity not found for product {product.name}",
                    status_code=400
                )
            
            # ✅ Check if enough stock available
            if product.quantity < requested_quantity:
                delivery_address.delete()
                return self.error_response(
                    f"Insufficient stock for {product.name}. Available: {product.quantity}, Requested: {requested_quantity}",
                    status_code=400
                )
            
            # ✅ Check if product is out of stock
            if product.stock_status == 'out_of_stock' or product.quantity <= 0:
                delivery_address.delete()
                return self.error_response(
                    f"Product {product.name} is out of stock",
                    status_code=400
                )
            
        # Step 3: Group by retailer and calculate totals
        retailer_data = {}
        total_amount = Decimal('0.00')
        response_products = []  # ✅ NEW: Store for response

        '''
        for item in cart_items:
            retailer = item.shop_product.retailer
            
            if not retailer or not retailer.stripe_connected:
                return self.error_response(
                    f"Retailer for {item.shop_product.name} not connected to Stripe",
                    status_code=400
                )
            
            if retailer.id not in retailer_data:
                retailer_data[retailer.id] = {
                    'retailer': retailer,
                    'products': [],
                    'product_total': Decimal('0.00'),
                    'delivery_charge': retailer.delivery_charge
                }
            
            product_total = item.shop_product.market_price * item.quantity
        '''
        for product in products:
            retailer = product.retailer
            #quantity = product_quantity_map[product.id]
            quantity = product_quantity_map.get(product.id, 0)
            if quantity == 0:
                delivery_address.delete()
                return self.error_response(
                    f"Quantity not found for product {product.name}",
                    status_code=400
                )

            if not retailer or not retailer.stripe_connected:
                delivery_address.delete()
                return self.error_response(
                    f"Retailer for the product '{product.name}' not connected to Stripe",
                    status_code=400
                )
            
            if retailer.id not in retailer_data:
                retailer_data[retailer.id] = {
                    'retailer': retailer,
                    'products': [],
                    'product_total': Decimal('0.00'),
                    'delivery_charge': retailer.delivery_charge
                }

            #This is the only place money is calculated. 
            #product_total = product.market_price * quantity

            #changed the above line with the below snippet for promo
            #========================================================================\
            '''
            if product.discounted_market_price!='null': ❌❌
                unit_price=product.discounted_market_price
            else: 
                unit_price=product.market_price
            '''
            '''
            ❌What actually happened on the above code snippet 

                In Python/Django, missing DB value is None, not the text 'null'.
                So condition became: None != 'null' → True
                -Because it is True, Python enters first block:
                unit_price = product.discounted_market_price # which is None
                Else block never runs.

                -Then later code does:
                    product_total = unit_price * quantity
                which means None * 1 → crash (500)

                So it was not that market_price was None.
                It was that your code never reached market_price fallback due to wrong comparison target ('null' string).
            
            '''
            if product.discounted_market_price is not None:
                base_unit_price = product.discounted_market_price
            else:
                base_unit_price = product.market_price
                
            if base_unit_price is None:
                delivery_address.delete()
                return self.error_response(
                    f"Price missing for product {product.name}",
                    status_code=400
                )
            
            vat_percent = product.vat if product.vat is not None else Decimal('0.00')
            vat_amount = base_unit_price * (vat_percent / Decimal('100'))
            unit_price = (base_unit_price + vat_amount).quantize(Decimal('0.01'))
            # ✅ Apply Buy X Get Y Free promo if active (Logic A: customer receives ordered quantity, price is reduced)
            if (product.promo_is_active
                    and product.promo_buy_quantity
                    and product.promo_free_quantity):
                from retailerapp.promo_utils import calculate_promo_price
                from math import floor
                product_total = calculate_promo_price(
                    unit_price=unit_price,
                    quantity=quantity,
                    promo_buy_qty=product.promo_buy_quantity,
                    promo_free_qty=product.promo_free_quantity
                )
                set_size = product.promo_buy_quantity + product.promo_free_quantity
                complete_sets = floor(quantity / set_size)
                free_items = complete_sets * product.promo_free_quantity
                promo_label = (
                    f"Buy {product.promo_buy_quantity} Get {product.promo_free_quantity} Free"
                    if free_items > 0 else None
                )
                total_received_quantity = quantity
            else:
                product_total = unit_price * quantity
                promo_label = None
                total_received_quantity = quantity
            #=========================================================================/
            # retailer_data[retailer.id]['products'].append({
            #     'name': item.shop_product.name,
            #     'quantity': item.quantity,
            #     'price': item.shop_product.market_price,
            #     'total': product_total
            # })
            retailer_data[retailer.id]['products'].append({
            'name': product.name,
            'quantity': total_received_quantity,   # ✅ total items customer receives (paid + free)
            'price': unit_price,
            'total': product_total,
            'promo_label': promo_label,      # ✅ e.g. "Buy 5 Get 1 Free" or None
            'product_obj': product,          # ✅ ADD THIS for later use
            'paid_quantity': quantity,       # ✅ original requested quantity for stock deduction
            })
            retailer_data[retailer.id]['product_total'] += product_total
            total_amount += product_total
            # ✅ Add to response list — show total received quantity (paid + free)
            response_products.append({
                'id': product.id,
                'name': product.name,
                'quantity': total_received_quantity,  # ✅ what customer actually receives
                #'price': str(product.market_price),
                'price': unit_price,
                'subtotal': str(product_total),
                'promo_label': promo_label,        # ✅ show customer what promo was applied
            })
        # Step 4: Calculate delivery charges
        total_delivery = sum(r['delivery_charge'] for r in retailer_data.values())
        
        if total_delivery > Decimal('5.00'):
            for retailer_id, data in retailer_data.items():
                proportion = data['product_total'] / total_amount
                data['delivery_share'] = (total_delivery * proportion).quantize(Decimal('0.01'))
        else:
            for data in retailer_data.values():
                data['delivery_share'] = data['delivery_charge']
        
        final_total = total_amount + total_delivery
        platform_fee = (final_total * Decimal(str(settings.STRIPE_PLATFORM_FEE_PERCENT)) / Decimal('100')).quantize(Decimal('0.01'))
        
        # Step 5: Build the split/order plan (saved now, executed after payment succeeds)
        fee_pct = Decimal(str(settings.STRIPE_PLATFORM_FEE_PERCENT))
        plan = {'retailers': []}
        for data in retailer_data.values():
            r_subtotal = data['product_total'] + data['delivery_share']
            r_fee = (r_subtotal * fee_pct / Decimal('100')).quantize(Decimal('0.01'))
            plan['retailers'].append({
                'retailer_id': data['retailer'].id,
                'product_amount': str(data['product_total']),
                'delivery_share': str(data['delivery_share']),
                'platform_fee_share': str(r_fee),
                'transfer_amount': str(r_subtotal - r_fee),
                'products': [
                    {
                        'product_id': p['product_obj'].id,
                        'name': p['name'],
                        'quantity': p['quantity'],          # total received (paid + free)
                        'price': str(p['price']),
                        'total': str(p['total']),
                    } for p in data['products']
                ],
            })

        # Step 5b: Create Payment record (unique idempotency_key blocks duplicates)
        from django.db import IntegrityError
        try:
            with transaction.atomic():
                payment = Payment.objects.create(
                    user=user,
                    total_amount=final_total,
                    platform_fee=platform_fee,
                    delivery_charge=total_delivery,
                    delivery_address=delivery_address,
                    status='pending',
                    idempotency_key=idem_key,
                    checkout_plan=plan,
                )
        except IntegrityError:
            # Parallel duplicate request won the race -> discard our address, replay theirs
            delivery_address.delete()
            existing = Payment.objects.filter(idempotency_key=idem_key).first()
            replay = _replay_checkout(self, existing) if existing else None
            if replay is not None:
                return replay
            return self.error_response("Duplicate request, please retry.", status_code=409)

        # Step 6: Create Stripe checkout session
        try:
            line_items = []
            for data in retailer_data.values():
                for product in data['products']:
                    
                    #================================================================\
                    #Added those lines for promo
                    # ✅ Build display name — include promo label if active
                    display_name = product['name']
                    if product.get('promo_label'):
                        display_name += f" [{product['promo_label']}]"
                    #=============================================================  /

                    line_items.append({
                        'price_data': {
                            'currency': 'gbp',
                            'product_data': {
                                #'name': product['name']
                                'name': display_name          # e.g. "Shampoo [Buy 5 Get 1 Free]"
                            },
                            #'unit_amount': int(product['price'] * 100) # ✅ already discounted total
                            'unit_amount': int(product['total'] * 100),  # ✅ already discounted total (220.00)
                        },
                        #'quantity': product['quantity']# quantity=1 because unit_amount already holds the full total
                        'quantity': 1                                 # ✅ total already includes quantity
                    })
            
            # Add delivery as line item
            line_items.append({
                'price_data': {
                    'currency': 'gbp',
                    'product_data': {'name': 'Delivery Charge'},
                    'unit_amount': int(total_delivery * 100)
                },
                'quantity': 1
            })
            
            session = stripe.checkout.Session.create(
                payment_method_types=['card'],
                line_items=line_items,
                mode='payment',
                success_url=f"{settings.BASE_URL}/payment/success?session_id={{CHECKOUT_SESSION_ID}}",
                cancel_url=f"{settings.BASE_URL}/payment/cancel",
                metadata={
                    'payment_id': payment.id,
                    'user_id': user.id,
                    'product_ids': ','.join(map(str, product_ids))  # ✅ NEW: Store product IDs
                },
                idempotency_key=f"checkout-session-payment-{payment.id}",
                # ❌ REMOVE THIS - Checkout Session doesn't support application_fee_amount
                # payment_intent_data={
                #     'application_fee_amount': int(platform_fee * 100)
                # }
            )
            '''
            ❌ ❌ ❌ Error I faced: ❌ ❌ ❌ 
            UNIQUE constraint failed: payments.payment_intent_id
            Request Method: POST
            Request URL: http://10.10.12.14:8000/payment/create-checkout/
            Django Version: 6.0.1
            Exception Type: IntegrityError
            Exception Value:
            UNIQUE constraint failed: payments.payment_intent_id

            Ans: 

            Why This Happens
                Stripe Checkout Session Flow:
                You create checkout session → No payment_intent exists yet
                User pays → Stripe creates payment_intent internally
                Webhook fires → Stripe sends payment_intent_id in webhook data
                You save it → Update Payment record with actual payment_intent_id

            Your Original Code:
                Created Payment with NULL payment_intent_id
                SQLite sees empty string as a value (not NULL)
                Second payment tries to save with empty string → UNIQUE constraint error


            '''
            # ✅ Save session ID (payment_intent_id is still NULL until Stripe confirms payment)
            payment.checkout_session_id = session.id
            payment.save(update_fields=['checkout_session_id', 'updated_at'])

            # NOTE: stock deduction, RetailerOrder / PaymentRetailerSplit creation and Stripe
            # transfers now happen ONLY after payment is confirmed -> see finalize_payment().

            return self.success_response(
                data={
                    'checkout_url': session.url,
                    'session_id': session.id,
                    'payment_id': payment.id,
                    'products': response_products,  # ✅ NEW
                    'delivery_address': {
                        'id': delivery_address.id,
                        'address_label': delivery_address.address_label,
                        'full_address': delivery_address.full_address
                    },
                    'summary': {
                        'subtotal': str(total_amount),
                        'delivery_charge': str(total_delivery),
                        'total': str(final_total)
                    }
                },
                message="Checkout session created",
                status_code=200
            )
        
        except stripe.error.StripeError as e:
            payment.status = 'failed'
            payment.idempotency_key = None  # allow a clean retry
            payment.save()
            return self.error_response(str(e), status_code=500)
# Add to paymentapp/views.py



@csrf_exempt
def stripe_webhook(request):
    """Handle Stripe webhook events (safe to receive the same event many times)."""
    payload = request.body
    sig_header = request.META.get('HTTP_STRIPE_SIGNATURE')

    try:
        event = stripe.Webhook.construct_event(
            payload, sig_header, settings.STRIPE_WEBHOOK_SECRET
        )
    except ValueError:
        return HttpResponse(status=400)
    except stripe.error.SignatureVerificationError:
        return HttpResponse(status=400)

    try:
        if event['type'] == 'checkout.session.completed':
            session = event['data']['object']
            if session.get('payment_status') == 'paid':
                handle_successful_payment(session)
        elif event['type'] == 'checkout.session.expired':
            session = event['data']['object']
            payment_id = (session.get('metadata') or {}).get('payment_id')
            if payment_id:
                Payment.objects.filter(id=payment_id, status='pending').update(
                    status='failed', idempotency_key=None
                )
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Stripe webhook processing failed")
        # 500 => Stripe retries later. Safe because processing is idempotent.
        return HttpResponse(status=500)

    return HttpResponse(status=200)


def handle_successful_payment(session):
    """Webhook entry point. Idempotent: duplicate events do nothing."""
    payment_id = session['metadata']['payment_id']
    return finalize_payment(payment_id, session.get('payment_intent'))


def finalize_payment(payment_id, payment_intent_id=None):
    """
    Called ONLY after Stripe confirms the payment (webhook or success page).

    IDEMPOTENT: the status flip pending -> completed is an atomic conditional UPDATE,
    so exactly one caller "claims" the payment. Any later/duplicate/concurrent call
    returns False and does nothing (no double stock deduction / orders / transfers).

    Does: create RetailerOrder + PaymentRetailerSplit from the plan saved at checkout
    (discount + VAT + promo already included), deduct stock, update retailer stats,
    and send Stripe transfers (with Stripe idempotency keys).
    """
    import logging
    from django.db.models import F
    from django.db.models.functions import Greatest
    from django.utils import timezone
    from retailerapp.models import RetailerProfile

    logger = logging.getLogger(__name__)

    with transaction.atomic():
        fields = {'status': 'completed', 'updated_at': timezone.now()}
        if payment_intent_id:
            fields['payment_intent_id'] = payment_intent_id

        claimed = Payment.objects.filter(id=payment_id).exclude(status='completed').update(**fields)
        if not claimed:
            return False  # already processed

        payment = Payment.objects.select_related('delivery_address').get(id=payment_id)
        plan = payment.checkout_plan or {}
        if not plan.get('retailers'):
            return True  # legacy payment (processed by the old flow) - nothing more to do

        address = payment.delivery_address

        # Best effort: link transfers to the original charge so funds don't need to be "available" yet
        source_txn = None
        if payment.payment_intent_id:
            try:
                intent = stripe.PaymentIntent.retrieve(payment.payment_intent_id)
                source_txn = getattr(intent, 'latest_charge', None)
            except Exception:
                source_txn = None

        stock_deductions = {}

        for entry in plan['retailers']:
            retailer = RetailerProfile.objects.get(id=entry['retailer_id'])
            product_amount = Decimal(entry['product_amount'])
            delivery_share = Decimal(entry['delivery_share'])
            platform_fee_share = Decimal(entry['platform_fee_share'])
            transfer_amount = Decimal(entry['transfer_amount'])
            subtotal = product_amount + delivery_share

            split = PaymentRetailerSplit.objects.create(
                payment=payment,
                retailer=retailer,
                product_amount=product_amount,
                delivery_share=delivery_share,
                platform_fee_share=platform_fee_share,
                total_transfer_amount=transfer_amount,
                transfer_status='pending',
            )

            order_count = 0
            for item in entry['products']:
                product = ShopProduct.objects.filter(id=item['product_id']).first()
                if product is None:
                    continue
                RetailerOrder.objects.create(
                    payment=payment,
                    retailer=retailer,
                    product=product,
                    product_name=item['name'],
                    quantity=item['quantity'],
                    unit_price=Decimal(item['price']),
                    total_amount=Decimal(item['total']),
                    delivery_address_label=getattr(address, 'address_label', '') or '',
                    delivery_full_address=getattr(address, 'full_address', '') or '',
                    delivery_area=getattr(address, 'area', '') or '',
                    delivery_postal_code=getattr(address, 'postal_code', None),
                    delivery_phone=getattr(address, 'phone_number', '') or '',
                    status='pending',
                )
                order_count += 1
                stock_deductions[product.id] = stock_deductions.get(product.id, 0) + int(item['quantity'])

            RetailerProfile.objects.filter(id=retailer.id).update(
                total_orders=F('total_orders') + order_count,
                total_sales=F('total_sales') + subtotal,
                total_pending=F('total_pending') + subtotal,
            )

            # ---- Stripe transfer (idempotent on Stripe side too) ----
            try:
                kwargs = dict(
                    amount=int(transfer_amount * 100),
                    currency='gbp',
                    destination=retailer.stripe_account_id,
                    transfer_group=str(payment.id),
                    metadata={'payment_id': payment.id, 'retailer_id': retailer.id},
                    idempotency_key=f"transfer-payment-{payment.id}-retailer-{retailer.id}",
                )
                if source_txn:
                    kwargs['source_transaction'] = source_txn
                transfer = stripe.Transfer.create(**kwargs)
                split.transfer_id = transfer.id
                split.transfer_status = 'completed'
            except Exception as e:
                split.transfer_status = 'failed'
                logger.error(f"Transfer failed (payment {payment.id}, retailer {retailer.id}): {e}")
            split.save(update_fields=['transfer_id', 'transfer_status'])

        # ---- Stock deduction (paid + free items), never below 0 ----
        for product_id, qty in stock_deductions.items():
            ShopProduct.objects.filter(id=product_id).update(
                quantity=Greatest(F('quantity') - qty, 0)
            )
        for product in ShopProduct.objects.filter(id__in=stock_deductions.keys()):
            product.save(update_fields=['stock_status'])  # save() recalculates stock_status

        return True

# Add these imports at top
from django.shortcuts import render
from django.views.decorators.csrf import csrf_exempt

# Add these views

def payment_success_view(request):
    """Render success page after payment"""
    session_id = request.GET.get('session_id')
    
    if not session_id:
        return render(request, 'paymentapp/cancel.html')
    
    try:
        # Retrieve session from Stripe
        session = stripe.checkout.Session.retrieve(session_id)
        
        # Get payment record
        #payment_id = session['metadata'].get('payment_id') #❌❌❌
        #❌❌Stripe's Python SDK returns objects, not plain dicts. session['metadata'] is a StripeObject, not a regular Python dict, so .get() doesn't work on it.

        payment_id = session.metadata['payment_id']
        '''
        The root rule: never call .get() directly on any Stripe object — session, session.metadata, session.payment_method_details are all StripeObject instances, not Python dicts. Use either object.attribute or object['key'] syntax instead.

        '''
        payment = Payment.objects.get(id=payment_id)

        # ✅ Fallback in case the webhook is delayed/missing. Idempotent: harmless if already processed.
        if session.payment_status == 'paid':
            try:
                finalize_payment(payment.id, session.payment_intent)
            except Exception:
                import traceback
                traceback.print_exc()
            payment.refresh_from_db()

        # Get card details (if available)
        card_last4 = '****'
        # if session.get('payment_method_details'):
        #     card_last4 = session['payment_method_details'].get('card', {}).get('last4', '****')
        '''
        # ✅ Fix 2: card details aren't on Session object at all
        # Use payment_intent instead to get card info
        '''

        try:
            if session.payment_intent:
                intent = stripe.PaymentIntent.retrieve(
                    session.payment_intent,
                    expand=['payment_method']
                )
                card_last4 = intent.payment_method.card.last4 or '****'
        except Exception:
            pass  # card_last4 stays as '****', not critical

        context = {
            'session_id': session_id,
            'payment_id': payment.id,
            'total_amount': payment.total_amount,
            'card_last4': card_last4,
            'status': payment.status
        }
        
        return render(request, 'paymentapp/success.html', context)
    
    # except (stripe.error.StripeError, Payment.DoesNotExist):
    #     return render(request, 'paymentapp/cancel.html')
    except Exception as e:
        import traceback
        traceback.print_exc()  # ✅ Shows the REAL error in terminal
        return render(request, 'paymentapp/cancel.html')

def payment_cancel_view(request):
    """Render cancel page when payment is cancelled"""
    return render(request, 'paymentapp/cancel.html')


#======================================================================================================
#Retailer sales 

# retailerapp/views.py

'''
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from django.db.models import Sum, Count
from django.db.models.functions import TruncMonth
from datetime import datetime
from dateutil.relativedelta import relativedelta
from decimal import Decimal

from paymentapp.models import PaymentRetailerSplit
from paymentapp.serializers import MonthlySalesSerializer


class RetailerMonthlySalesView(StandardResponseMixin, APIView):

    permission_classes = [IsAuthenticated]

    def get(self, request):

        user = request.user

        if user.role != 'retailer' or not hasattr(user, 'retailer_profile'):
            return self.error_response("Unauthorized - retailer access only", status_code=403)

        retailer = user.retailer_profile

        years_back = int(request.query_params.get('years', 1))

        end_date = datetime.now().date()
        start_date = end_date - relativedelta(years=years_back)

        queryset = (
            PaymentRetailerSplit.objects
            .filter(
                retailer=retailer,
                payment__status='pending', # will change it to payment status 'complete' later at production
                payment__created_at__date__gte=start_date,
                payment__created_at__date__lte=end_date
            )
            .annotate(month=TruncMonth('payment__created_at'))
            .values('month')
            .annotate(
                total_sales=Sum('product_amount'),
                order_count=Count('payment', distinct=True)
            )
        )

        # Convert queryset to dictionary
        sales_map = {}

        for row in queryset:
            key = row['month'].strftime("%Y-%m")
            sales_map[key] = row

        # Generate full month list
        result = []

        current = start_date.replace(day=1)

        while current <= end_date:

            key = current.strftime("%Y-%m")

            row = sales_map.get(key)

            total_sales = row['total_sales'] if row else Decimal('0.00')
            order_count = row['order_count'] if row else 0

            result.append({
                "year": current.year,
                "month_index": current.month - 1,   # Jan=0
                "month_name": current.strftime("%B"),
                "total_sales": total_sales,
                "order_count": order_count
            })

            current += relativedelta(months=1)

        serializer = MonthlySalesSerializer(result, many=True)

        lifetime_total = PaymentRetailerSplit.objects.filter(
            retailer=retailer,
            payment__status='completed'
        ).aggregate(total=Sum('product_amount'))['total'] or Decimal('0.00')

        return self.success_response(
            data={
                "monthly_sales": serializer.data,
                "lifetime_total_sales": str(lifetime_total),
                "currency": "GBP"
            },
            message="Monthly sales retrieved successfully",
            status_code=200
        )


'''


from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from django.db.models import Sum, Count
from django.db.models.functions import ExtractMonth
from decimal import Decimal
import calendar

from paymentapp.models import PaymentRetailerSplit
from paymentapp.serializers import SalesChartSerializer


class RetailerMonthlySalesChartView(StandardResponseMixin, APIView):

    permission_classes = [IsAuthenticated]

    def get(self, request):

        user = request.user

        if user.role != "retailer" or not hasattr(user, "retailer_profile"):
            return self.error_response("Unauthorized", status_code=403)

        retailer = user.retailer_profile
        from datetime import datetime
        #year = int(request.query_params.get("year"))
        year = int(request.query_params.get("year", datetime.now().year))

        queryset = (
            PaymentRetailerSplit.objects
            .filter(
                retailer=retailer,
                payment__status__in=["pending", "completed"],
                payment__created_at__year=year
            )
            .annotate(month=ExtractMonth("payment__created_at"))
            .values("month")
            .annotate(
                sales=Sum("product_amount"),
                orders=Count("payment", distinct=True)
            )
        )

        data_map = {row["month"]: row for row in queryset}

        labels = []
        sales = []
        orders = []

        for m in range(1, 13):

            labels.append(calendar.month_abbr[m])

            row = data_map.get(m)

            sales.append(row["sales"] if row else Decimal("0.00"))
            orders.append(row["orders"] if row else 0)

        response_data = {
            "labels": labels,
            "sales": sales,
            "orders": orders
        }

        serializer = SalesChartSerializer(response_data)

        return self.success_response(
            data=serializer.data,
            message="Monthly sales chart retrieved of a specific year",
            status_code=200
        )


from rest_framework.generics import ListAPIView
from rest_framework.permissions import IsAuthenticated
from .models import RetailerOrder
from .serializers import UserOrderSerializer

# [OLD/UNUSED API - COMMENTED OUT IN paymentapp/urls.py] GET /payment/my-orders/
class MyOrdersView(ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = UserOrderSerializer

    def get_queryset(self):
        return RetailerOrder.objects.filter(
            payment__user=self.request.user
        ).select_related('retailer', 'payment').order_by('-created_at')







