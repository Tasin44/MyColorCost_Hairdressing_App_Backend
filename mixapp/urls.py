# mixapp/urls.py
from django.urls import path,include
from rest_framework.routers import DefaultRouter
from .views import (
    # Shop Products
    ShopProductListView, ShopProductDetailView,
 
    # User Products (Inventory)
    UserProductListView, UserProductDetailView,
 
    # Mixes
    CheckMixCreationView, MixListCreateView,
    MixDetailView, MixAddProductView,
    MixRemoveProductView, MixStatsView,
 
    # Reviews
    ProductReviewListView, UserReviewsView, MixGeneratePDFView,
    MixSetChargedAmountView,MixViewSet,
    
    # Barcode & Manual Entry
    ScanBarcodeView, ManualProductEntryView,
    UpdateScannedProductView,ProductScanHistoryView,
    AddToCartView, ViewCartView, RemoveFromCartView, UpdateCartItemView,
    ExpenseViewSet,RetailerProductsListView,UserInventoryProductsView,FinancialOverviewView,
    EarningOverviewView , # ✅ ADD THIS
    AccountsDashboardOverviewView
)
from .new_views import (
    NewMixView, NewMixDetailView,
    NewMixCreateViewV2, NewMixUpdateViewV2,
    NewExpenseView, NewExpenseDetailView, MonthlyExpenseDeleteView,
    AccountsDepartmentView, AccountsDepartmentDetailView,
)
 
app_name = 'mixapp'

# Create router and register viewsets
router = DefaultRouter()
router.register(r'mixes', MixViewSet, basename='mix')
# [COMMENTED OUT - DUPLICATE API] Replaced by NewExpenseView (/mix/expenses/) & NewExpenseDetailView (/mix/expenses/<expense_id>/)
# router.register(r'expenses', ExpenseViewSet, basename='expense')  # ✅ ADD THIS

urlpatterns = [
    # ===== NEW API ENDPOINTS =====
    # V2 — must come BEFORE 'mixes/new/' to avoid URL conflicts
    path('mixes/new/new/', NewMixCreateViewV2.as_view(), name='new-mix-create-v2'),
    path('mixes/new/new/<int:mix_id>/', NewMixUpdateViewV2.as_view(), name='new-mix-update-v2'),
    path('mixes/new/', NewMixView.as_view(), name='new-mix-create-list'),
    path('mixes/<int:mix_id>/new/', NewMixDetailView.as_view(), name='new-mix-detail'),

    # ===== NEW EXPENSE API (no frequency field) =====
    path('expenses/', NewExpenseView.as_view(), name='new-expense-list-create'),
    path('expenses/monthly/', MonthlyExpenseDeleteView.as_view(), name='monthly-expense-delete'),
    path('expenses/<int:expense_id>/', NewExpenseDetailView.as_view(), name='new-expense-detail'),

    # ===== ACCOUNTS DEPARTMENT =====
    path('accounts_department/', AccountsDepartmentView.as_view(), name='accounts-department'),
    path('accounts_department/<int:override_id>/', AccountsDepartmentDetailView.as_view(), name='accounts-department-detail'),

    # Shop Products (Master Catalog)
    path('shop-products/', ShopProductListView.as_view(), name='shop-product-list'),

    path('shop-products/<int:product_id>/', ShopProductDetailView.as_view(), name='shop-product-detail'),
 
    # User Products (Inventory)
    path('inventory/', UserProductListView.as_view(), name='user-product-list'),
    path('inventory/<int:user_product_id>/', UserProductDetailView.as_view(), name='user-product-detail'),
 
    # Mix Creation Check
    # [COMMENTED OUT - OLD/UNUSED API] GET /mix/mixes/check/
    # path('mixes/check/', CheckMixCreationView.as_view(), name='check-mix-creation'),
 
    # Mixes
    path('mixes/', MixListCreateView.as_view(), name='mix-list-create'),
    path('mixes/<int:mix_id>/', MixDetailView.as_view(), name='mix-detail'),
    # [COMMENTED OUT - OLD/UNUSED API] POST /mix/mixes/<mix_id>/add-product/ & DELETE /mix/mixes/<mix_id>/products/<mix_product_id>/
    # path('mixes/<int:mix_id>/add-product/', MixAddProductView.as_view(), name='mix-add-product'),
    # path('mixes/<int:mix_id>/products/<int:mix_product_id>/', MixRemoveProductView.as_view(), name='mix-remove-product'),
 
    # Mix Statistics
    path('mixes/stats/', MixStatsView.as_view(), name='mix-stats'),
 
    # Product Reviews
    path('shop-products/<int:product_id>/reviews/', ProductReviewListView.as_view(), name='product-reviews'),
    # [COMMENTED OUT - OLD/UNUSED API] GET /mix/my-reviews/, POST /mix/mixes/<mix_id>/generate-pdf/, PATCH /mix/mixes/<mix_id>/set-charge/
    # path('my-reviews/', UserReviewsView.as_view(), name='user-reviews'),
    # path("mixes/<int:mix_id>/generate-pdf/", MixGeneratePDFView.as_view()),

    # path('mixes/<int:mix_id>/set-charge/', MixSetChargedAmountView.as_view(), name='mix-set-charge'),

    # ✅ Include router URLs
    path('', include(router.urls)),
    path('scan-barcode/', ScanBarcodeView.as_view(), name='scan-barcode'),
    path('manual-product-entry/', ManualProductEntryView.as_view(), name='manual-product-entry'),
    path('update-scanned-product/<int:product_id>/', UpdateScannedProductView.as_view(), name='update-scanned-product'),  
    # [COMMENTED OUT - OLD/UNUSED API] GET /mix/scan-history/
    # path('scan-history/', ProductScanHistoryView.as_view(), name='scan-history'),  # ✅ ADD THIS



    # Cart APIs
    # [COMMENTED OUT - UNUSED API] /mix/cart/add/, /mix/cart/, /mix/cart/<cart_item_id>/, /mix/cart/<cart_item_id>/update/
    # path('cart/add/', AddToCartView.as_view(), name='add-to-cart'),
    # path('cart/', ViewCartView.as_view(), name='view-cart'),
    # path('cart/<int:cart_item_id>/', RemoveFromCartView.as_view(), name='remove-from-cart'),
    # path('cart/<int:cart_item_id>/update/', UpdateCartItemView.as_view(), name='update-cart'),


    #=======================================================
    # ✅ NEW: Retailer products (for purchasing)
    # [COMMENTED OUT - DUPLICATE/UNUSED API] GET /mix/retailer-products/
    # path('retailer-products/', RetailerProductsListView.as_view(), name='retailer-products-list'),
    
    # ✅ NEW: User inventory (scanned + manual)
    # [COMMENTED OUT - DUPLICATE/UNUSED API] GET /mix/user-inventory/ (replaced by /mix/inventory/)
    # path('user-inventory/', UserInventoryProductsView.as_view(), name='user-inventory'),

    #===========================================================
    # [COMMENTED OUT - OLD/DUPLICATE API] GET /mix/financial-overview/ (replaced by /mix/earning-overview/ & /mix/accounts_department/)
    # path('financial-overview/', FinancialOverviewView.as_view(), name='financial-overview'),
    path('earning-overview/', EarningOverviewView.as_view(), name='earning-overview'),  # ✅ ADD THIS

    #==========================================================
    # [COMMENTED OUT - OLD/DUPLICATE API] GET /mix/overview/ (replaced by /mix/accounts_department/)
    # path('overview/', AccountsDashboardOverviewView.as_view(), name='dashboard-overview'),
]




