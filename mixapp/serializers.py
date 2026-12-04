# mixapp/serializers.py
from rest_framework import serializers
from django.db import transaction
from django.utils import timezone
from decimal import Decimal
from django.core.validators import MinValueValidator
from .models import ShopProduct, UserProduct, Mix, MixProduct, ProductReview,ShoppingCart
from clientapp.models import Client
from django.conf import settings
#================================================productapp-serializers.py==========================================================================================
#===================================================================================================================================================================

class ShopProductListSerializer(serializers.ModelSerializer):
    """Lightweight serializer for product listings"""
    image_url = serializers.SerializerMethodField()
    retailer_name = serializers.SerializerMethodField()
    price_with_vat = serializers.SerializerMethodField()  # ✅ computed: (discounted_price or market_price) + VAT

    class Meta:
        model = ShopProduct
        fields = [
            'id', 'name', 'image_url','description', 'market_price','discounted_market_price','average_rating', 'total_reviews',
            'quantity', 'stock_status', 'retailer_name'  ,'vat',
            'promo_is_active', 'promo_buy_quantity', 'promo_free_quantity',  #added for promo
            'price_with_vat',  # ✅ added: final price the customer pays (base price + VAT)
        ]
    '''
    def get_image_url(self, obj):
        """Get absolute URL for product image"""
        if obj.image:
            request = self.context.get('request')
            if request:
                return request.build_absolute_uri(obj.image.url)
            return obj.image.url
        return None
    '''
    
    def get_image_url(self, obj):
        """Get absolute URL for product image"""
        if obj.image:
            return f"{settings.BASE_URL}{obj.image.url}"
            # request = self.context.get('request')
            # if request:
            #     return request.build_absolute_uri(obj.image.url)
            #return obj.image.url
        return None
    
    # ✅ ADD THIS METHOD
    def get_retailer_name(self, obj):
        """Returns retailer business name or 'Unknown'"""
        if obj.retailer:
            return obj.retailer.business_name
        return "Unknown"

    def get_price_with_vat(self, obj):
        """Returns base price + VAT.
        Base price = discounted_market_price if available, else market_price.
        VAT field stores the percentage (e.g. 10.00 means 10%).
        """
        base_price = obj.discounted_market_price if obj.discounted_market_price is not None else obj.market_price
        if base_price is None:
            return None
        vat_percent = obj.vat if obj.vat is not None else Decimal('0.00')
        vat_amount = base_price * (vat_percent / Decimal('100'))
        return str((base_price + vat_amount).quantize(Decimal('0.01')))
 
class ShopProductDetailSerializer(serializers.ModelSerializer):
    """Detailed serializer for single product view"""
    image_url = serializers.SerializerMethodField()
    in_stock = serializers.BooleanField(read_only=True)
    retailer_name = serializers.SerializerMethodField()  # ✅ ADD THIS
    delivery_areas = serializers.SerializerMethodField()  # ✅ ADD THIS
    delivery_charge = serializers.SerializerMethodField()  # ✅ ADD THIS
    price_with_vat = serializers.SerializerMethodField()


    class Meta:
        model = ShopProduct
        fields = [
            'id', 'name', 'description', 'image_url',
            'market_price','discounted_market_price', 'average_rating',
            'total_reviews', 'barcode', 'stock_quantity','in_stock','expiry_date', 'created_at','api_data',  # ✅ ADD THIS
            'quantity', 'stock_status', 'retailer_name', 'vat', 'price_with_vat', # ✅ ADD THESE
            'delivery_areas', 'delivery_charge' , # ✅ ADD THESE
            'promo_is_active', 'promo_buy_quantity', 'promo_free_quantity',  #added for promo
        ]
    
    '''
    def get_image_url(self, obj):
        if obj.image:
            request = self.context.get('request')
            if request:
                return request.build_absolute_uri(obj.image.url)
            return obj.image.url
        return None
    '''
    def get_image_url(self, obj):
        """Get absolute URL for product image"""
        if obj.image:
            return f"{settings.BASE_URL}{obj.image.url}"
            # request = self.context.get('request')
            # if request:
            #     return request.build_absolute_uri(obj.image.url)
            #return obj.image.url
        return None
    # ✅ ADD THIS METHOD
    def get_retailer_name(self, obj):
        if obj.retailer:
            return obj.retailer.business_name
        return "Unknown"

    def get_price_with_vat(self, obj):
        base_price = obj.discounted_market_price if obj.discounted_market_price is not None else obj.market_price
        if base_price is None:
            return None
        vat_percent = obj.vat if obj.vat is not None else Decimal('0.00')
        vat_amount = base_price * (vat_percent / Decimal('100'))
        return str((base_price + vat_amount).quantize(Decimal('0.01')))
    
    # ✅ ADD THIS METHOD
    def get_delivery_areas(self, obj):
        """Get all delivery areas for this retailer"""
        if obj.retailer:
            return list(
                obj.retailer.delivery_areas.filter(is_active=True)
                .values_list('area_name', flat=True)
            )
        return []
    
    # ✅ ADD THIS METHOD
    def get_delivery_charge(self, obj):
        """Get retailer's delivery charge"""
        if obj.retailer:
            return str(obj.retailer.delivery_charge)
        return "0.00"
 
class UserProductSerializer(serializers.ModelSerializer):
    """Serializer for user's product inventory"""
    product_name = serializers.CharField(source='product.name', read_only=True)
    product_image = serializers.SerializerMethodField()
    market_price = serializers.DecimalField(
        source='product.market_price',
        max_digits=10,
        decimal_places=2,
        read_only=True
    )
    scanned_at = serializers.SerializerMethodField()  # ✅ CHANGE TO METHOD FIELD
 
    class Meta:
        model = UserProduct
        fields = [
            'id', 'product', 'product_name', 'product_image',
            'market_price', 'user_price', 'current_weight_grams',
            'is_available', 'scanned_at', 'last_used_at'
        ]
        read_only_fields = ['id', 'last_used_at']
    '''
    def get_product_image(self, obj):
        """Get product image URL"""
        if obj.product.image:
            request = self.context.get('request')
            if request:
                return request.build_absolute_uri(obj.product.image.url)
            return obj.product.image.url
        return None
    '''
    def get_product_image(self, obj):
        """Get absolute URL for product image"""
        # if obj.image:
        #     return f"{settings.BASE_URL}{obj.image.url}"
        if obj.product and obj.product.image:  # ✅ CORRECT - access through product FK
            return f"{settings.BASE_URL}{obj.product.image.url}"
        return None
    # ✅ ADD THIS METHOD
    def get_scanned_at(self, obj):
        """Only show scanned_at if not manual entry"""
        # Check if this is manual entry context
        is_manual_entry = self.context.get('is_manual_entry', False)
        
        if is_manual_entry:
            return None  # Don't return for manual entries
        
        return obj.scanned_at.isoformat() if obj.scanned_at else None
 
class CreateUserProductSerializer(serializers.ModelSerializer):
    """Serializer for adding product to user inventory"""
    product_id = serializers.IntegerField(write_only=True)
 
    class Meta:
        model = UserProduct
        fields = ['product_id', 'user_price', 'current_weight_grams']
        extra_kwargs = {
            'user_price': {'required': False}  # ✅ MAKE OPTIONAL
        }
 
    def validate_product_id(self, value):
        """Validate product exists"""
        try:
            ShopProduct.objects.get(id=value)
        except ShopProduct.DoesNotExist:
            raise serializers.ValidationError("Product not found")
        return value
 
    def validate_user_price(self, value):
        """Validate user price is positive"""
        #if value <= 0:
        if value is not None and value <= 0:  # ✅ ADD NULL CHECK
            raise serializers.ValidationError("Price must be greater than 0")
        return value
 
    def validate_current_weight_grams(self, value):
        """Validate weight is non-negative"""
        if value < 0:
            raise serializers.ValidationError("Weight cannot be negative")
        return value
 
    @transaction.atomic
    def create(self, validated_data):
        """Create or update user product"""
        user = self.context['request'].user
        product_id = validated_data.pop('product_id')
        product = ShopProduct.objects.get(id=product_id)
 
        # Check if product already exists for user
        user_product, created = UserProduct.objects.get_or_create(
            user=user,
            product=product,
            defaults={
                'user_price': validated_data.get('user_price'),
                'current_weight_grams': validated_data['current_weight_grams'],
                'is_available': validated_data['current_weight_grams'] > 0
            }
        )
 
        # If not created, update existing
        if not created:
            # user_product.user_price = validated_data['user_price']
            if 'user_price' in validated_data:  # ✅ ONLY UPDATE IF PROVIDED
                user_product.user_price = validated_data['user_price']
            user_product.current_weight_grams += validated_data['current_weight_grams']
            user_product.is_available = user_product.current_weight_grams > 0
            user_product.save(update_fields=[
                'user_price', 'current_weight_grams', 'is_available'
            ])
 
        return user_product
 

# [OLD/UNUSED API - COMMENTED OUT IN mixapp/urls.py] Used by /mix/cart/ endpoints
class ShoppingCartSerializer(serializers.ModelSerializer):
    shop_product = ShopProductDetailSerializer(read_only=True)
    shop_product_id = serializers.IntegerField(write_only=True)
    total_price = serializers.DecimalField(read_only=True, max_digits=10, decimal_places=2)
    product_name = serializers.CharField(source='shop_product.name', read_only=True)
    product_image_url = serializers.SerializerMethodField()
    
    class Meta:
        model = ShoppingCart
        fields = [
            'id', 'shop_product', 'shop_product_id', 'quantity',
            'total_price', 'product_name', 'product_image_url',
            'added_at'
        ]
        read_only_fields = ['id', 'total_price', 'product_name', 'product_image_url', 'added_at']
    
    def get_product_image_url(self, obj):
        if obj.shop_product.image:
            return obj.shop_product.image.url
        return None
    
    def validate_quantity(self, value):
        if value < 1:
            raise serializers.ValidationError('Quantity must be at least 1.')
        return value


class ScanProductSerializer(serializers.Serializer):
    barcode = serializers.CharField(max_length=100, required=False)
    qr_code = serializers.CharField(max_length=100, required=False)
    product_id = serializers.IntegerField(required=False)
    scanned_weight = serializers.DecimalField(
        max_digits=10, decimal_places=2, required=False,
        validators=[MinValueValidator(0)]
    )
    latitude = serializers.DecimalField(max_digits=9, decimal_places=6, required=False)
    longitude = serializers.DecimalField(max_digits=9, decimal_places=6, required=False)
    
    def validate(self, data):
        # At least one identifier must be provided
        identifiers = ['barcode', 'qr_code', 'product_id']
        if not any(data.get(identifier) for identifier in identifiers):
            raise serializers.ValidationError(
                'Provide at least one of: barcode, qr_code, or product_id'
            )
        return data


class ProductSearchSerializer(serializers.Serializer):
    query = serializers.CharField(required=False)
    category = serializers.CharField(required=False)
    min_price = serializers.DecimalField(max_digits=10, decimal_places=2, required=False)
    max_price = serializers.DecimalField(max_digits=10, decimal_places=2, required=False)
    min_rating = serializers.DecimalField(max_digits=3, decimal_places=2, required=False)
    retailer = serializers.CharField(required=False)
    in_stock = serializers.BooleanField(required=False)
    page = serializers.IntegerField(default=1, min_value=1)
    limit = serializers.IntegerField(default=20, min_value=1, max_value=100)


class InventoryStatsSerializer(serializers.Serializer):
    total_products = serializers.IntegerField()
    available_products = serializers.IntegerField()
    low_stock_products = serializers.IntegerField()
    bleach_products = serializers.IntegerField()
    total_inventory_value = serializers.DecimalField(max_digits=12, decimal_places=2)
    category_distribution = serializers.DictField()



#=========================================================Mixapp===========================================================================================================
#==========================================================================================================================================================================
class MixProductSerializer(serializers.ModelSerializer):
    """Serializer for products within a mix"""
    # # bleach_timer_started_at = serializers.DateTimeField(
    # #     format='%Y-%m-%d %H:%M:%S',  # or use iso-8601 format
    # #     required=False,
    # #     allow_null=True
    # # )
    # bleach_timer_started_at = serializers.SerializerMethodField()
    class Meta:
        model = MixProduct
        fields = [
            'id', 'product_name', 'used_weight', 'market_price',
            'user_price', 'each_item_cost','is_bleach_timer_on','bleach_timer_start_time','bleach_timer_duration'
        ]
        read_only_fields = ['id', 'each_item_cost']
 
    # def get_bleach_timer_started_at(self, obj):
    #     return obj.bleach_timer_started_at.isoformat() if obj.bleach_timer_started_at else None


# ...existing code...

class MixProductInputSerializer(serializers.Serializer):
    """Serializer for product input when creating mix"""
    user_product_id = serializers.IntegerField()
    used_weight = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal('0.01')
    )
    # user_price = serializers.DecimalField(
    #     max_digits=10,
    #     decimal_places=2,
    #     min_value=Decimal('0.01')
    # )
    market_price = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        required=False,
        allow_null=True
    )
    # ✅ ADD these to MixProductInputSerializer
    is_bleach_timer_on = serializers.BooleanField(default=False)
    bleach_timer_start_time = serializers.CharField(required=False, allow_null=True, allow_blank=True, max_length=50)
    bleach_timer_duration = serializers.CharField(required=False, allow_null=True, allow_blank=True, max_length=30)
    user_price = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, allow_null=True)  # ADD THI

    def validate_user_product_id(self, value):
        """Validate user product exists and is available"""
        user = self.context['request'].user
        
        # Get correct owner
        if user.role == 'staff' and hasattr(user, 'staff_profile'):
            owner = user.staff_profile.main_user
        else:
            owner = user
        
        try:
            user_product = UserProduct.objects.get(id=value, user=owner)
        except UserProduct.DoesNotExist:
            raise serializers.ValidationError("Product not found in inventory")
        
        if not user_product.is_available:
            raise serializers.ValidationError("This product is not available")
        
        return value

    def validate(self, data):
        """Validate sufficient weight is available"""
        user = self.context['request'].user
        
        # Get correct owner
        if user.role == 'staff' and hasattr(user, 'staff_profile'):
            owner = user.staff_profile.main_user
        else:
            owner = user
        
        try:
            user_product = UserProduct.objects.get(
                id=data['user_product_id'],
                user=owner
            )
        except UserProduct.DoesNotExist:
            raise serializers.ValidationError({
                'user_product_id': "Product not found in inventory"
            })

        # Check if sufficient weight is available
        if user_product.current_weight_grams < data['used_weight']:
            raise serializers.ValidationError({
                'used_weight': f"Insufficient weight. Available: {user_product.current_weight_grams}g"
            })

        # Store user_product in validated_data for later use
        data['user_product'] = user_product
        
        return data

# ...existing code...


# [OLD/UNUSED API - COMMENTED OUT IN mixapp/urls.py] Used by POST /mix/mixes/<mix_id>/add-product/
class AddProductToMixSerializer(serializers.Serializer):
    """Serializer for adding a product to a mix"""
    user_product_id = serializers.IntegerField()
    used_weight = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal('0.01')
    )
    #start_bleach_timer = serializers.BooleanField(default=False)
    market_price = serializers.DecimalField(max_digits=10, decimal_places=2,
    required=False,  # ✅ ADD THIS
    allow_null=True  # ✅ ADD THIS
    )

    # user_price = serializers.DecimalField(  # ✅ ADD THIS FIELD
    #     max_digits=10,
    #     decimal_places=2,
    #     min_value=Decimal('0.01')
    # )



    #charged_amount = serializers.DecimalField(max_digits=10, decimal_places=2)
    #bleach_timer_start_time = serializers.CharField(required=False,
   # allow_null=True)
    # ✅ Be MORE explicit - don't let DRF auto-detect
    bleach_timer_start_time = serializers.CharField(
        required=False,
        allow_null=True,
        allow_blank=True,  # Add this
        max_length=50      # Add this
    )
    # is_bleach_timer_on = serializers.BooleanField()
    # bleach_timer_duration = serializers.CharField(   # ✅ ADD
    #     required=False,
    #     allow_null=True
    # )
    is_bleach_timer_on = serializers.BooleanField(default=False)  # Add default
    bleach_timer_duration = serializers.CharField(
        required=False,
        allow_null=True,
        allow_blank=True,  # Add this
        max_length=30      # Add this
    )
    def validate_user_product_id(self, value):
        """Validate user product exists and is available"""
        user = self.context['request'].user
        # ✅ FIX: Get correct owner
        if user.role == 'staff' and hasattr(user, 'staff_profile'):
            owner = user.staff_profile.main_user
        else:
            owner = user
        try:
            #user_product = UserProduct.objects.get(id=value, user=user)
            user_product = UserProduct.objects.get(id=value, user=owner)
        except UserProduct.DoesNotExist:
            raise serializers.ValidationError("Product not found in your inventory")
 
        if not user_product.is_available:
            raise serializers.ValidationError("This product is not available")
 
        return value
 
    # def validate(self, data):
    #     """Validate sufficient weight is available"""
    #     user = self.context['request'].user
    #     user_product = UserProduct.objects.get(
    #         id=data['user_product_id'],
    #         user=user
    #     )
 
    #     if user_product.current_weight_grams < data['used_weight']:
    #         raise serializers.ValidationError({
    #             'used_weight': f"Insufficient weight. Available: {user_product.current_weight_grams}g"
    #         })
 
    #     data['user_product'] = user_product
    #     return data
    def validate(self, data):
        """Validate sufficient weight is available"""
        user = self.context['request'].user
        
        # ✅ FIX: Use same owner logic as validate_user_product_id
        if user.role == 'staff' and hasattr(user, 'staff_profile'):
            owner = user.staff_profile.main_user
        else:
            owner = user
        
        try:
            user_product = UserProduct.objects.get(
                id=data['user_product_id'],
                user=owner  # ✅ Use owner instead of user
            )
        except UserProduct.DoesNotExist:
            raise serializers.ValidationError({
                'user_product_id': "Product not found in inventory"
            })
 
        if user_product.current_weight_grams < data['used_weight']:
            raise serializers.ValidationError({
                'used_weight': f"Insufficient weight. Available: {user_product.current_weight_grams}g"
            })
 
        data['user_product'] = user_product
        return data
 
class MixListSerializer(serializers.ModelSerializer):
    """Lightweight serializer for mix listings"""
    client_name = serializers.CharField(source='client.name', read_only=True)
    client_id = serializers.IntegerField(source='client.id', read_only=True, allow_null=True)  # ✅ ADD THIS
    product_count = serializers.SerializerMethodField()
    created_by = serializers.SerializerMethodField()
 
    class Meta:
        model = Mix
        fields = [
            'id', 'mix_name', 'client_name','client_id', 'service_type',
            'total_cost', 'charged_amount', 'profit',
            'created_date', 'created_time', 'product_count',
            'created_by'
        ]
 
    def get_product_count(self, obj):
        """Get number of products in mix"""
        # Use prefetch_related in view to avoid N+1
        if hasattr(obj, 'mix_products'):
            return obj.mix_products.count()
        return 0
 
    def get_created_by(self, obj):
        """Return who created the mix"""
        if obj.sub_user:
            return {
                'type': 'staff',
                'name': obj.sub_user.name,
                #'id': obj.sub_user.id,      # ✅ Get User ID, not SubUser ID
                'id': obj.sub_user.user.id,  # ✅ CHANGED: Get the actual User ID
                'email': obj.sub_user.email       # Optional: add email
            }
        return {
            'type': 'owner',
            'name': obj.user.name or obj.user.email,
            'id': obj.user.id,
            'email': obj.user.email
        }
 
 
class MixDetailSerializer(serializers.ModelSerializer):
    """Detailed serializer for single mix view"""
    client_name = serializers.CharField(source='client.name', read_only=True)
    # client_id = serializers.IntegerField(source='client.id', read_only=True)
    products = MixProductSerializer(source='mix_products', many=True, read_only=True)
    client_id = serializers.IntegerField(source='client.id', read_only=True, allow_null=True)
    created_by = serializers.SerializerMethodField()
 
    class Meta:
        model = Mix
        fields = [
            'id', 'mix_name', 'client_name','client_id',
            'service_type', 'charged_amount', 'total_cost',
            'profit', 'created_date', 'created_time',
            'pdf_url', 'products', 'created_by', 'created_at'
        ]
 
    def get_created_by(self, obj):
        """Return who created the mix"""
        if obj.sub_user:
            return {
                'type': 'staff',
                'name': obj.sub_user.name,
                'id': obj.sub_user.user.id,  # ✅ CHANGED: Get the actual User ID
                'email': obj.sub_user.email
            }
        return {
            'type': 'owner',
            'name': obj.user.name or obj.user.email,
            'id': obj.user.id,
            'email': obj.user.email
        }

#previous
# class CreateMixSerializer(serializers.ModelSerializer):
#     # client_id = serializers.IntegerField(write_only=True)
#     created_date = serializers.SerializerMethodField()
#     created_time = serializers.SerializerMethodField()
#     class Meta:
#         model = Mix
#         fields = [
#             'mix_name', 'service_type', 'created_date', 'created_time'
#         ]
#     def validate_mix_name(self, value):
#         if not value or not value.strip():
#             raise serializers.ValidationError("Mix name is required")
#         return value.strip()

#     def get_created_date(self, obj):
#         return obj.created_at.date()

#     def get_created_time(self, obj):
#         return obj.created_at.time()
    
#     @transaction.atomic
#     def create(self, validated_data):
#         """Create mix"""
#         user = self.context['request'].user
#         # Create mix
#         mix = Mix.objects.create(
#             user=user,
#             sub_user=None,  # Set if request from staff
#             **validated_data
#         )
#         return mix



class CreateMixSerializer(serializers.ModelSerializer):
    """Serializer for creating a new mix with products in one request"""
    products = MixProductInputSerializer(many=True, write_only=True)
    charged_amount = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        required=False,
        allow_null=True
    )
    # is_bleach_timer_on = serializers.BooleanField(default=False)
    # bleach_timer_start_time = serializers.CharField(
    #     required=False,
    #     allow_null=True,
    #     allow_blank=True,
    #     max_length=50
    # )
    # bleach_timer_duration = serializers.CharField(
    #     required=False,
    #     allow_null=True,
    #     allow_blank=True,
    #     max_length=30
    # )
    
    class Meta:
        model = Mix
        # fields = [
        #     'mix_name', 'service_type', 'charged_amount',
        #     'is_bleach_timer_on', 'bleach_timer_start_time', 
        #     'bleach_timer_duration', 'products'
        # ]
        fields = ['mix_name', 'service_type', 'charged_amount', 'products']  # ✅ Only these

    def validate_mix_name(self, value):
        """Validate mix name"""
        if not value or not value.strip():
            raise serializers.ValidationError("Mix name is required")
        return value.strip()
    
    def validate_products(self, products):
        """Validate products list"""
        if not products:
            raise serializers.ValidationError("At least one product is required")
        
        user = self.context['request'].user
        if user.role == 'staff' and hasattr(user, 'staff_profile'):
            owner = user.staff_profile.main_user
        else:
            owner = user
        
        # Validate each product
        for product in products:
            user_product_id = product['user_product_id']
            used_weight = product['used_weight']
            
            try:
                user_product = UserProduct.objects.get(id=user_product_id, user=owner)
            except UserProduct.DoesNotExist:
                raise serializers.ValidationError(
                    f"Product with id {user_product_id} not found in inventory"
                )
            
            if not user_product.is_available:
                raise serializers.ValidationError(
                    f"Product '{user_product.product.name}' is not available"
                )
            
            if user_product.current_weight_grams < used_weight:
                raise serializers.ValidationError(
                    f"Insufficient weight for '{user_product.product.name}'. "
                    f"Available: {user_product.current_weight_grams}g"
                )
        
        return products
    
    @transaction.atomic
    def create(self, validated_data):
        """Create mix with all products in one transaction"""
        user = self.context['request'].user
        
        # Determine owner and sub_user
        if user.role == 'staff' and hasattr(user, 'staff_profile'):
            staff_profile = user.staff_profile
            owner = staff_profile.main_user
            sub_user = staff_profile
        else:
            owner = user
            sub_user = None
        
        # Extract products and bleach timer data
        products_data = validated_data.pop('products')
        # is_bleach_timer_on = validated_data.pop('is_bleach_timer_on', False)
        # bleach_timer_start_time = validated_data.pop('bleach_timer_start_time', None)
        # bleach_timer_duration = validated_data.pop('bleach_timer_duration', None)
        
        # Create mix
        mix = Mix.objects.create(
            user=owner,
            sub_user=sub_user,
            **validated_data
        )
        
        # Add products to mix
        for product_data in products_data:
            user_product = UserProduct.objects.get(
                id=product_data['user_product_id'],
                user=owner
            )
            
            # Get market_price
            market_price = product_data.get('market_price')
            if not market_price:
                market_price = user_product.product.market_price

            raw_user_price = product_data.get('user_price') or user_product.user_price
            original_weight = user_product.original_weight_grams  # never changes
            price_per_gram = Decimal(str(raw_user_price)) / original_weight if original_weight > 0 else Decimal('0')
            print(price_per_gram)

            used_weight = product_data['used_weight']
            each_item_cost = (price_per_gram * used_weight).quantize(Decimal('0.01'))
            print(each_item_cost)
            # if original_weight > 0:
            #     each_item_cost = (Decimal(str(raw_user_price)) / original_weight * used_weight).quantize(Decimal('0.01'))
            # else:
            #     each_item_cost = Decimal('0.00')

            # Create mix product
            MixProduct.objects.create(
                mix=mix,
                user_product=user_product,
                product_name=user_product.product.name,
                used_weight=product_data['used_weight'],
                market_price=market_price,

                # REMOVE: user_price=product_data['user_price'],
                #user_price=user_product.user_price,  # ← always per 100g

                # user_price=product_data.get('user_price') or user_product.user_price,
                user_price=raw_user_price,  # ✅ Store TOTAL price, not per 100g

                is_bleach_timer_on=product_data.get('is_bleach_timer_on', False),  # ✅ From product
                bleach_timer_start_time=product_data.get('bleach_timer_start_time'),  # ✅ From product
                bleach_timer_duration=product_data.get('bleach_timer_duration'),  # ✅ From product

                each_item_cost=each_item_cost  # ← SET DIRECTLY
            )
            
            # Reduce product weight
            # user_product.reduce_weight(product_data['used_weight'])  # NOT reducing weight as requested
        
        # Calculate mix total cost and profit
        mix.calculate_total_cost()
        
        # Update client statistics if client exists
        if mix.client:
            mix.client.update_stats()
        
        return mix

# ...existing code...
 
class UpdateMixSerializer(serializers.ModelSerializer):
    """Serializer for updating mix details"""
 
    class Meta:
        model = Mix
        # fields = ['mix_name', 'service_type', 'charged_amount']
        fields = ['mix_name', 'service_type']
 
    def validate_charged_amount(self, value):
        """Validate charged amount"""
        if value is not None and value < 0:
            raise serializers.ValidationError("Charged amount cannot be negative")
        return value
 
 
class ProductReviewSerializer(serializers.ModelSerializer):
    """Serializer for product reviews"""
    user_name = serializers.CharField(source='user.name', read_only=True)
 
    class Meta:
        model = ProductReview
        fields = [
            'id', 'user_name', 'rating', 'review_text',
            'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']
 
 
class CreateProductReviewSerializer(serializers.ModelSerializer):
    """Serializer for creating product review"""
    product_id = serializers.IntegerField(write_only=True)
 
    class Meta:
        model = ProductReview
        fields = ['product_id', 'rating', 'review_text']
 
    def validate_product_id(self, value):
        """Validate product exists"""
        try:
            ShopProduct.objects.get(id=value)
        except ShopProduct.DoesNotExist:
            raise serializers.ValidationError("Product not found")
        return value
 
    def validate_rating(self, value):
        """Validate rating is between 1 and 5"""
        if not 1 <= value <= 5:
            raise serializers.ValidationError("Rating must be between 1 and 5")
        return value
 
    @transaction.atomic
    def create(self, validated_data):
        """Create or update review"""
        user = self.context['request'].user
        product_id = validated_data.pop('product_id')
        product = ShopProduct.objects.get(id=product_id)
 
        # Create or update review
        review, created = ProductReview.objects.update_or_create(
            user=user,
            product=product,
            defaults=validated_data
        )
 
        # Update product rating
        product.update_rating()
 
        return review
 
 
class MixStatsSerializer(serializers.Serializer):
    """Serializer for mix statistics"""
    total_mixes = serializers.IntegerField()
    total_profit = serializers.DecimalField(max_digits=15, decimal_places=2)
    total_revenue = serializers.DecimalField(max_digits=15, decimal_places=2)
    total_cost = serializers.DecimalField(max_digits=15, decimal_places=2)
    mixes_this_month = serializers.IntegerField()
    most_used_service_type = serializers.CharField()
 

class AssignClientSerializer(serializers.Serializer):
    client_id = serializers.IntegerField()

# [OLD/UNUSED API - COMMENTED OUT IN mixapp/urls.py] Used by PATCH /mix/mixes/<mix_id>/set-charge/
class SetChargedAmountSerializer(serializers.Serializer):
    charged_amount = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal('0.01')
    )


#-------------------------------------------------------------------------------------------------------------
class BarcodeScanRequestSerializer(serializers.Serializer):
    """Serializer for barcode scan request"""
    barcode = serializers.CharField(
        max_length=100,
        required=True,
        help_text="Scanned barcode/UPC"
    )
    
    def validate_barcode(self, value):
        """Validate barcode format"""
        if not value or not value.strip():
            raise serializers.ValidationError("Barcode cannot be empty")
        return value.strip()


class BarcodeScanResponseSerializer(serializers.Serializer):
    """Serializer for barcode scan response"""
    found_in_db = serializers.BooleanField()
    found_in_api = serializers.BooleanField()
    manual_entry_required = serializers.BooleanField()
    product = serializers.SerializerMethodField()
    message = serializers.CharField()
    
    def get_product(self, obj):
        """Return product data if available"""
        product_data = obj.get('product')
        
        if product_data:
            # If it's a ShopProduct instance
            if hasattr(product_data, 'id'):
                return ShopProductDetailSerializer(product_data, context=self.context).data
            # If it's dict from API
            return product_data
        return None


class ManualProductEntrySerializer(serializers.Serializer):
    """Serializer for manual product entry"""
    name = serializers.CharField(max_length=255, required=True)
    description = serializers.CharField(required=False, allow_blank=True)
    market_price = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal('0.01'),
        required=True
    )
    current_weight_grams = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal('0.01'),
        required=True
    )
    barcode = serializers.CharField(max_length=100, required=False, allow_blank=True)
    image = serializers.ImageField(required=False, allow_null=True)
    expiry_date = serializers.DateField(required=False, allow_null=True)
    
    def validate_name(self, value):
        """Validate product name"""
        if not value or not value.strip():
            raise serializers.ValidationError("Product name is required")
        return value.strip()


class UpdateScannedProductSerializer(serializers.Serializer):
    """Update scanned product with manual price and weight"""
    market_price = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal('0.01'),
        required=False
    )
    current_weight_grams = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal('0.01'),
        required=False
    )
    user_price = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal('0.01'),
        required=False,
        help_text="Optional: User's custom price per 100g"
    )
    description = serializers.CharField(  # ✅ ADD THIS
        required=False,
        allow_blank=True,
        max_length=1000
    )
    def validate(self, data):
        """At least one field must be provided"""
        if not any(data.values()):
            raise serializers.ValidationError(
                "At least one of market_price, current_weight_grams, or user_price must be provided"
            )
        return data


from rest_framework import serializers
from .models import Expense

# [OLD/DUPLICATE API - COMMENTED OUT IN mixapp/urls.py] Used by ExpenseViewSet (replaced by NewExpenseSerializer)
class ExpenseSerializer(serializers.ModelSerializer):
    class Meta:
        model = Expense
        fields = ['id', 'user', 'expense_name', 'amount', 'category', 'frequency', 'description', 'image', 'created_at', 'updated_at']
        read_only_fields = ['id', 'user', 'created_at', 'updated_at']


#=========================================================================================================================================================
#Expense overview

from rest_framework import serializers
from django.db.models import Sum, Q
from django.utils import timezone
from datetime import timedelta
from decimal import Decimal
from .models import Mix, ShoppingCart
from paymentapp.models import Payment

# [OLD/DUPLICATE API - COMMENTED OUT IN mixapp/urls.py] Used by GET /mix/financial-overview/
class MonthlyOverviewSerializer(serializers.Serializer):
    month = serializers.CharField()
    year = serializers.IntegerField()
    total_profit = serializers.DecimalField(max_digits=10, decimal_places=2)
    total_cost = serializers.DecimalField(max_digits=10, decimal_places=2)
    net_amount = serializers.DecimalField(max_digits=10, decimal_places=2)

# class FinancialOverviewSerializer(serializers.Serializer):
#     overview = MonthlyOverviewSerializer(many=True, read_only=True)
#     period = serializers.CharField(read_only=True)
    
    '''
        def get_overview_data(self, user, months=12):
        overview_data = []
        current_date = timezone.now()
        
        for i in range(months):
            # Calculate month start and end dates
            target_date = current_date - timedelta(days=30 * i)
            month_start = target_date.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
            
            if target_date.month == 12:
                month_end = target_date.replace(year=target_date.year + 1, month=1, day=1)
            else:
                month_end = target_date.replace(month=target_date.month + 1, day=1)
            
            # ✅ Get profit from Mix creation
            mix_filter = Q(created_at__gte=month_start, created_at__lt=month_end)
            
            if user.role == 'owner':
                # Owner sees their own mixes + staff mixes
                #mix_filter &= Q(user=user) | Q(sub_user__main_user=user, sub_user__is_active=True) #❌Owner only sees their own mixes (Mix.objects.filter(user=user) already includes mixes created by staff because user field stores the owner)
                # ✅ FIX: Remove sub_user__is_active (field doesn't exist)
                # Owner sees their own mixes + all staff mixes
                mix_filter &= Q(user=user)  # Owner's mixes only
            else:
                # Staff/self-employed see only their own mixes
                mix_filter &= Q(user=user)
            
            total_profit = Mix.objects.filter(mix_filter).aggregate(
                total=Sum('profit')
            )['total'] or Decimal('0.00')
            
            # ✅ Get costs from Payment (checkout)
            payment_filter = Q(
                created_at__gte=month_start,
                created_at__lt=month_end,
                status='completed'  # Only count completed payments
            )
            
            if user.role == 'owner':
                # Owner sees their own payments + staff payments
                #❌payment_filter &= Q(user=user) | Q(user__sub_user__main_user=user, user__sub_user__is_active=True) #Payment filter - Staff can't make payments (only owners buy products), so both see their own payments
                # ✅ FIX: Owner sees only their own payments
                payment_filter &= Q(user=user)
            else:
                # Staff/self-employed see only their own payments
                payment_filter &= Q(user=user)
            
            total_cost = Payment.objects.filter(payment_filter).aggregate(
                total=Sum('total_amount')
            )['total'] or Decimal('0.00')
            
            overview_data.append({
                'month': target_date.strftime('%B'),
                'year': target_date.year,
                'total_profit': float(total_profit),
                'total_cost': float(total_cost),
                'net_amount': float(total_profit - total_cost)
            })
        
        return overview_data


    '''
    # def get_single_month_data(self, user, month, year):
    #     """
    #     Get data for a specific month and year
    #     """
    #     from django.utils import timezone
    #     from datetime import datetime
        
    #     # Create month start and end dates
    #     month_start = timezone.make_aware(datetime(year, month, 1))
        
    #     if month == 12:
    #         month_end = timezone.make_aware(datetime(year + 1, 1, 1))
    #     else:
    #         month_end = timezone.make_aware(datetime(year, month + 1, 1))
        
    #     # Get profit from Mix creation
    #     mix_filter = Q(created_at__gte=month_start, created_at__lt=month_end)
        
    #     if user.role == 'owner':
    #         mix_filter &= Q(user=user)
    #     else:
    #         mix_filter &= Q(user=user)
        
    #     total_profit = Mix.objects.filter(mix_filter).aggregate(
    #         total=Sum('profit')
    #     )['total'] or Decimal('0.00')
        
    #     # Get costs from Payment (checkout)
    #     payment_filter = Q(
    #         created_at__gte=month_start,
    #         created_at__lt=month_end,
    #         status='completed'
    #     )
        
    #     if user.role == 'owner':
    #         payment_filter &= Q(user=user)
    #     else:
    #         payment_filter &= Q(user=user)
        
    #     total_cost = Payment.objects.filter(payment_filter).aggregate(
    #         total=Sum('total_amount')
    #     )['total'] or Decimal('0.00')
        
    #     month_names = [
    #         'January', 'February', 'March', 'April', 'May', 'June',
    #         'July', 'August', 'September', 'October', 'November', 'December'
    #     ]
        
    #     return [{
    #         'month': month_names[month - 1],
    #         'year': year,
    #         'total_profit': float(total_profit),
    #         'total_cost': float(total_cost),
    #         'net_amount': float(total_profit - total_cost)
    #     }]
    
    # def get_overview_data(self, user, months=12):
    #     """
    #     Get monthly profit from mixes and costs from checkout payments
    #     """
    #     overview_data = []
    #     current_date = timezone.now()
        
    #     for i in range(months):
    #         # Calculate month start and end dates
    #         target_date = current_date - timedelta(days=30 * i)
    #         month_start = target_date.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
            
    #         if target_date.month == 12:
    #             month_end = target_date.replace(year=target_date.year + 1, month=1, day=1)
    #         else:
    #             month_end = target_date.replace(month=target_date.month + 1, day=1)
            
    #         # Get profit from Mix creation
    #         mix_filter = Q(created_at__gte=month_start, created_at__lt=month_end)
            
    #         if user.role == 'owner':
    #             mix_filter &= Q(user=user)
    #         else:
    #             mix_filter &= Q(user=user)
            
    #         total_profit = Mix.objects.filter(mix_filter).aggregate(
    #             total=Sum('profit')
    #         )['total'] or Decimal('0.00')
            
    #         # Get costs from Payment (checkout)
    #         payment_filter = Q(
    #             created_at__gte=month_start,
    #             created_at__lt=month_end,
    #             status='completed'
    #         )
            
    #         if user.role == 'owner':
    #             payment_filter &= Q(user=user)
    #         else:
    #             payment_filter &= Q(user=user)
            
    #         total_cost = Payment.objects.filter(payment_filter).aggregate(
    #             total=Sum('total_amount')
    #         )['total'] or Decimal('0.00')
            
    #         overview_data.append({
    #             'month': target_date.strftime('%B'),
    #             'year': target_date.year,
    #             'total_profit': float(total_profit),
    #             'total_cost': float(total_cost),
    #             'net_amount': float(total_profit - total_cost)
    #         })
        
    #     return overview_data


# ✅ Move these functions OUTSIDE the serializer class
def get_single_month_overview(user, month, year):
    """Get data for a specific month and year"""
    from django.utils import timezone
    from datetime import datetime
    
    month_start = timezone.make_aware(datetime(year, month, 1))
    
    if month == 12:
        month_end = timezone.make_aware(datetime(year + 1, 1, 1))
    else:
        month_end = timezone.make_aware(datetime(year, month + 1, 1))
    
    mix_filter = Q(created_at__gte=month_start, created_at__lt=month_end)
    mix_filter &= Q(user=user)
    
    total_profit = Mix.objects.filter(mix_filter).aggregate(
        total=Sum('profit')
    )['total'] or Decimal('0.00')
    
    payment_filter = Q(
        created_at__gte=month_start,
        created_at__lt=month_end,
        status='completed'
    )
    payment_filter &= Q(user=user)
    
    total_cost = Payment.objects.filter(payment_filter).aggregate(
        total=Sum('total_amount')
    )['total'] or Decimal('0.00')
    
    month_names = [
        'January', 'February', 'March', 'April', 'May', 'June',
        'July', 'August', 'September', 'October', 'November', 'December'
    ]
    
    return [{
        'month': month_names[month - 1],
        'year': year,
        'total_profit': float(total_profit),
        'total_cost': float(total_cost),
        'net_amount': float(total_profit - total_cost)
    }]


def get_multiple_months_overview(user, months=12):
    """Get monthly profit from mixes and costs from checkout payments"""
    overview_data = []
    current_date = timezone.now()
    
    for i in range(months):
        target_date = current_date - timedelta(days=30 * i)
        month_start = target_date.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        
        if target_date.month == 12:
            month_end = target_date.replace(year=target_date.year + 1, month=1, day=1)
        else:
            month_end = target_date.replace(month=target_date.month + 1, day=1)
        
        mix_filter = Q(created_at__gte=month_start, created_at__lt=month_end)
        mix_filter &= Q(user=user)
        
        total_profit = Mix.objects.filter(mix_filter).aggregate(
            total=Sum('profit')
        )['total'] or Decimal('0.00')
        
        payment_filter = Q(
            created_at__gte=month_start,
            created_at__lt=month_end,
            status='completed'
        )
        payment_filter &= Q(user=user)
        
        total_cost = Payment.objects.filter(payment_filter).aggregate(
            total=Sum('total_amount')
        )['total'] or Decimal('0.00')
        
        overview_data.append({
            'month': target_date.strftime('%B'),
            'year': target_date.year,
            'total_profit': float(total_profit),
            'total_cost': float(total_cost),
            'net_amount': float(total_profit - total_cost)
        })
    
    return overview_data


# [OLD/DUPLICATE API - COMMENTED OUT IN mixapp/urls.py] Used by GET /mix/financial-overview/
class FinancialOverviewSerializer(serializers.Serializer):
    overview = MonthlyOverviewSerializer(many=True, read_only=True)
    period = serializers.CharField(read_only=True)


# ============================================================
# Earning Overview (Income by Mix Creation + Expense by Product Purchase)
# ============================================================

def get_earning_overview(user, year=None):
    """
    Returns monthly income (from mix charged_amount) 
    and expense (from completed payments) for owner/self_employed only.
    """
    from django.utils import timezone
    from datetime import datetime
    
    if not year:
        year = timezone.now().year
    
    month_names = [
        'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
        'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'
    ]
    
    income_by_mix = []
    expense_by_product = []
    
    for month_num in range(1, 13):
        month_start = timezone.make_aware(datetime(year, month_num, 1))
        if month_num == 12:
            month_end = timezone.make_aware(datetime(year + 1, 1, 1))
        else:
            month_end = timezone.make_aware(datetime(year, month_num + 1, 1))
        
        # ✅ Income = charged_amount from Mix (owner sees all mixes including staff)
        income = Mix.objects.filter(
            user=user,
            created_at__gte=month_start,
            created_at__lt=month_end,
            charged_amount__isnull=False
        ).aggregate(total=Sum('charged_amount'))['total'] or Decimal('0.00')
        
        # ✅ Expense = completed payments (product purchases)
        expense = Payment.objects.filter(
            user=user,
            created_at__gte=month_start,
            created_at__lt=month_end,
            status='completed'
        ).aggregate(total=Sum('total_amount'))['total'] or Decimal('0.00')
        
        income_by_mix.append({
            'month': month_names[month_num - 1],
            'amount': float(income)
        })
        
        expense_by_product.append({
            'month': month_names[month_num - 1],
            'amount': float(expense)
        })
    
    return {
        'income_by_mix_creation': income_by_mix,
        'expense_by_product_purchase': expense_by_product
    }


#=====================================================================================================

class Accountsdepartment(serializers.Serializer):
    """Serializer for dashboard overview"""

    # User details
    user_id = serializers.IntegerField()
    name = serializers.CharField()
    email = serializers.CharField()
    role = serializers.CharField()
    profile_image = serializers.SerializerMethodField()

    # Financial summary
    total_income = serializers.DecimalField(max_digits=12, decimal_places=2)
    total_expense = serializers.DecimalField(max_digits=12, decimal_places=2)
    net_profit = serializers.DecimalField(max_digits=12, decimal_places=2)

    # Filter info
    filter_type = serializers.CharField()   # 'monthly' or 'yearly'
    filter_year = serializers.IntegerField()
    filter_month = serializers.IntegerField(allow_null=True)

    def get_profile_image(self, obj):
        request = self.context.get('request')
        image = obj.get('profile_image')
        if image and request:
            return request.build_absolute_uri(image.url)
        return None


# [OLD/DUPLICATE API - COMMENTED OUT IN mixapp/urls.py] Used by GET /mix/overview/
class MonthlyBreakdownSerializer(serializers.Serializer):
    """Month by month breakdown for yearly filter"""
    month = serializers.IntegerField()
    month_name = serializers.CharField()
    income = serializers.DecimalField(max_digits=12, decimal_places=2)
    expense = serializers.DecimalField(max_digits=12, decimal_places=2)
    net_profit = serializers.DecimalField(max_digits=12, decimal_places=2)
