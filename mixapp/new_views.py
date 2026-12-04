# mixapp/new_views.py
#
# NEW views only — existing mixapp/views.py is untouched.
#

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework import status
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from django.db import transaction
from django.utils import timezone
from django.db.models import Q, Sum
from decimal import Decimal
from calendar import month_name as calendar_month_name

from .models import Mix, Bowl, BowlProduct, Expense, AccountsOverride
from clientapp.models import Client
from .new_serializers import (
    NewMixCreateSerializer,
    NewMixListSerializer,
    NewMixDetailSerializer,
    NewMixCreateSerializerV2,
    NewMixDetailSerializerV2,
    NewExpenseSerializer,
    AccountsOverrideSerializer,
)

import logging
logger = logging.getLogger(__name__)


class NewStandardResponseMixin:
    """Consistent API response format."""

    def success_response(self, data=None, message="Success", status_code=200):
        return Response({
            "success": True,
            "statusCode": status_code,
            "message": message,
            "data": data,
        }, status=status_code)

    def error_response(self, message, status_code=400, data=None):
        return Response({
            "success": False,
            "statusCode": status_code,
            "message": message,
            "data": data,
        }, status=status_code)

    def serializer_error_response(self, errors, status_code=400):
        message = "Validation failed"
        for field, field_errors in errors.items():
            if field == 'non_field_errors':
                message = field_errors[0] if field_errors else message
                break
            else:
                error_text = field_errors[0] if field_errors else str(field_errors)
                message = f"{field}: {error_text}"
                break
        return self.error_response(message, status_code=status_code, data=errors)


# ===========================================================================
# New Mix Create + List
# ===========================================================================

class NewMixView(NewStandardResponseMixin, APIView):
    """
    GET  /mix/mixes/new/   → List all mixes (owner sees all; staff sees own)
    POST /mix/mixes/new/   → Create a new mix with bowls

    POST body:
    {
        "client_id": 5,
        "service_type": "2",          // ServiceType ID or name
        "bowls": [
            {
                "service_name": "Hair Color",
                "mix_name": "Spa mix14",
                "charged_amount": 400,
                "bleach_timer_start_time": "2024-01-23T10:30:00",
                "products": [
                    {
                        "user_product_id": 26,
                        "used_weight": 5,
                        "user_price": 200,
                        "market_price": 200
                    }
                ]
            }
        ]
    }
    """
    permission_classes = [IsAuthenticated]

    def _get_owner_and_sub(self, user):
        if user.role == 'staff' and hasattr(user, 'staff_profile'):
            return user.staff_profile.main_user, user.staff_profile
        return user, None

    def get(self, request):
        """List all mixes in new format (with bowls)."""
        user = request.user
        owner, sub_user = self._get_owner_and_sub(user)

        queryset = Mix.objects.filter(user=owner).select_related(
            'client', 'user', 'sub_user', 'service_type_fk'
        ).prefetch_related('bowls__bowl_products')

        # Staff sees only their own mixes
        if sub_user:
            queryset = queryset.filter(sub_user=sub_user)

        # Optional filters
        client_id = request.query_params.get('client_id')
        if client_id:
            queryset = queryset.filter(client_id=client_id)

        service_type = request.query_params.get('service_type', '').strip()
        if service_type:
            queryset = queryset.filter(
                Q(service_type__iexact=service_type) |
                Q(service_type_fk__name__iexact=service_type)
            )

        from_date = request.query_params.get('from_date')
        to_date = request.query_params.get('to_date')
        if from_date:
            queryset = queryset.filter(created_at__date__gte=from_date)
        if to_date:
            queryset = queryset.filter(created_at__date__lte=to_date)

        queryset = queryset.order_by('-created_date', '-created_time')

        serializer = NewMixListSerializer(queryset, many=True, context={'request': request})
        return self.success_response(
            data={
                'mixes': serializer.data,
                'total_count': queryset.count(),
            },
            message="Mixes retrieved successfully.",
        )

    @transaction.atomic
    def post(self, request):
        """Create a new mix with bowls."""
        user = request.user
        if user.role not in ['owner', 'staff', 'self_employed']:
            return self.error_response(
                "You don't have permission to create mixes.",
                status_code=403,
            )

        serializer = NewMixCreateSerializer(
            data=request.data,
            context={'request': request},
        )
        if not serializer.is_valid():
            return self.serializer_error_response(serializer.errors)

        try:
            mix = serializer.save()
        except Exception as e:
            logger.exception(f"Error creating mix: {e}")
            return self.error_response(f"Server error: {str(e)}", status_code=500)

        return self.success_response(
            data=NewMixDetailSerializer(mix, context={'request': request}).data,
            message="Mix created successfully.",
            status_code=201,
        )


class NewMixDetailView(NewStandardResponseMixin, APIView):
    """
    GET /mix/mixes/<mix_id>/new/  → Retrieve a single mix with full bowl detail
    """
    permission_classes = [IsAuthenticated]

    def _get_mix(self, request, mix_id):
        user = request.user
        if user.role == 'staff' and hasattr(user, 'staff_profile'):
            owner = user.staff_profile.main_user
            sub_user = user.staff_profile
            try:
                return Mix.objects.select_related(
                    'client', 'user', 'sub_user', 'service_type_fk'
                ).prefetch_related(
                    'bowls__bowl_products__user_product__product'
                ).get(id=mix_id, user=owner, sub_user=sub_user)
            except Mix.DoesNotExist:
                return None
        else:
            try:
                return Mix.objects.select_related(
                    'client', 'user', 'sub_user', 'service_type_fk'
                ).prefetch_related(
                    'bowls__bowl_products__user_product__product'
                ).get(id=mix_id, user=user)
            except Mix.DoesNotExist:
                return None

    def get(self, request, mix_id):
        mix = self._get_mix(request, mix_id)
        if not mix:
            return self.error_response("Mix not found.", status_code=404)
        return self.success_response(
            data=NewMixDetailSerializer(mix, context={'request': request}).data,
            message="Mix retrieved successfully.",
        )


# ===========================================================================
# V2: New Mix Create  —  POST /mix/mixes/new/new/
# ===========================================================================

class NewMixCreateViewV2(NewStandardResponseMixin, APIView):
    """
    POST /mix/mixes/new/new/

    Revised mix creation flow:
    - charged_amount at top-level (not per-bowl)
    - service_date at top-level (stored as Mix.created_date)
    - bleach_timer_start_time at bowl level
    - current_weight_grams is NOT decremented

    Existing POST /mix/mixes/new/ is completely untouched.
    """
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def post(self, request):
        user = request.user
        if user.role not in ['owner', 'staff', 'self_employed']:
            return self.error_response(
                "You don't have permission to create mixes.",
                status_code=403,
            )

        serializer = NewMixCreateSerializerV2(
            data=request.data,
            context={'request': request},
        )
        if not serializer.is_valid():
            return self.serializer_error_response(serializer.errors)

        try:
            mix = serializer.save()
        except Exception as e:
            logger.exception(f"Error creating mix (V2): {e}")
            return self.error_response(f"Server error: {str(e)}", status_code=500)

        return self.success_response(
            data=NewMixDetailSerializerV2(mix, context={'request': request}).data,
            message="Mix created successfully.",
            status_code=201,
        )

# ===========================================================================
# V2: New Mix Update  —  PATCH /mix/mixes/new/new/<id>/
# ===========================================================================
from .new_serializers import NewMixUpdateSerializerV2

class NewMixUpdateViewV2(NewStandardResponseMixin, APIView):
    """
    PATCH /mix/mixes/new/new/<id>/
    
    Replaces bowls completely if 'bowls' are provided in the payload.
    Otherwise updates top-level mix fields.
    """
    permission_classes = [IsAuthenticated]

    def _get_mix(self, request, mix_id):
        user = request.user
        if user.role == 'owner':
            return Mix.objects.filter(id=mix_id, user=user).first()
        elif user.role in ['staff', 'self_employed']:
            return Mix.objects.filter(
                Q(user=user) | Q(sub_user__user=user)
            ).filter(id=mix_id).first()
        return None

    @transaction.atomic
    def patch(self, request, mix_id):
        mix = self._get_mix(request, mix_id)
        if not mix:
            return self.error_response("Mix not found.", status_code=404)

        serializer = NewMixUpdateSerializerV2(
            mix,
            data=request.data,
            partial=True,
            context={'request': request},
        )
        if not serializer.is_valid():
            return self.serializer_error_response(serializer.errors)

        try:
            updated_mix = serializer.save()
        except Exception as e:
            logger.exception(f"Error updating mix (V2): {e}")
            return self.error_response(f"Server error: {str(e)}", status_code=500)

        return self.success_response(
            data=NewMixDetailSerializerV2(updated_mix, context={'request': request}).data,
            message="Mix updated successfully.",
        )


# ===========================================================================
# New Expense API  —  POST/GET /mix/expenses/
#                     PATCH/DELETE /mix/expenses/<id>/
# frequency field is intentionally excluded (model field kept, just not used here)
# ===========================================================================

class NewExpenseView(NewStandardResponseMixin, APIView):
    """
    GET  /mix/expenses/           → list all expenses for the authenticated user
    POST /mix/expenses/           → create a new expense (no frequency field)
    """
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def _get_owner(self, user):
        if user.role == 'staff' and hasattr(user, 'staff_profile'):
            return user.staff_profile.main_user
        return user

    def get(self, request):
        owner = self._get_owner(request.user)
        expenses = Expense.objects.filter(user=owner).order_by('-created_at')
        serializer = NewExpenseSerializer(
            expenses, many=True, context={'request': request}
        )
        return self.success_response(
            data={
                'expenses': serializer.data,
                'total_count': expenses.count(),
            },
            message="Expenses retrieved successfully.",
        )

    @transaction.atomic
    def post(self, request):
        serializer = NewExpenseSerializer(
            data=request.data,
            context={'request': request},
        )
        if not serializer.is_valid():
            return self.serializer_error_response(serializer.errors)

        owner = self._get_owner(request.user)
        expense = serializer.save(user=owner)
        return self.success_response(
            data=NewExpenseSerializer(expense, context={'request': request}).data,
            message="Expense created successfully.",
            status_code=201,
        )


class NewExpenseDetailView(NewStandardResponseMixin, APIView):
    """
    PATCH  /mix/expenses/<expense_id>/  → update an expense
    DELETE /mix/expenses/<expense_id>/  → delete a specific expense
    """
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def _get_owner(self, user):
        if user.role == 'staff' and hasattr(user, 'staff_profile'):
            return user.staff_profile.main_user
        return user

    def _get_expense(self, request, expense_id):
        owner = self._get_owner(request.user)
        try:
            return Expense.objects.get(id=expense_id, user=owner)
        except Expense.DoesNotExist:
            return None

    def get(self, request, expense_id):
        expense = self._get_expense(request, expense_id)
        if not expense:
            return self.error_response("Expense not found.", status_code=404)
        return self.success_response(
            data=NewExpenseSerializer(expense, context={'request': request}).data,
            message="Expense retrieved successfully.",
        )

    @transaction.atomic
    def patch(self, request, expense_id):
        expense = self._get_expense(request, expense_id)
        if not expense:
            return self.error_response("Expense not found.", status_code=404)

        serializer = NewExpenseSerializer(
            expense,
            data=request.data,
            partial=True,
            context={'request': request},
        )
        if not serializer.is_valid():
            return self.serializer_error_response(serializer.errors)

        expense = serializer.save()
        return self.success_response(
            data=NewExpenseSerializer(expense, context={'request': request}).data,
            message="Expense updated successfully.",
        )

    @transaction.atomic
    def delete(self, request, expense_id):
        expense = self._get_expense(request, expense_id)
        if not expense:
            return self.error_response("Expense not found.", status_code=404)

        expense_name = expense.expense_name
        expense.delete()
        return self.success_response(
            message=f"Expense '{expense_name}' deleted successfully.",
        )


class MonthlyExpenseDeleteView(NewStandardResponseMixin, APIView):
    """
    DELETE /mix/expenses/monthly/?year=2026&month=12
    (also accepts {"year": 2026, "month": 12} in request body)
    Deletes all expenses for the authenticated user in the given year & month.
    """
    permission_classes = [IsAuthenticated]

    def _get_owner(self, user):
        if user.role == 'staff' and hasattr(user, 'staff_profile'):
            return user.staff_profile.main_user
        return user

    @transaction.atomic
    def delete(self, request):
        raw_year = request.query_params.get('year') or request.data.get('year')
        raw_month = request.query_params.get('month') or request.data.get('month')

        if raw_year is None or raw_month is None:
            return self.error_response(
                "Both 'year' and 'month' are required (e.g. ?year=2026&month=12).",
                status_code=400,
            )

        try:
            year = int(raw_year)
            month = int(raw_month)
        except (ValueError, TypeError):
            return self.error_response("Invalid 'year' or 'month' format.", status_code=400)

        if not (1 <= month <= 12):
            return self.error_response("Month must be between 1 and 12.", status_code=400)

        owner = self._get_owner(request.user)
        queryset = Expense.objects.filter(
            user=owner,
            created_at__year=year,
            created_at__month=month,
        )
        deleted_count, _ = queryset.delete()
        month_label = calendar_month_name[month]

        return self.success_response(
            data={
                'year': year,
                'month': month,
                'month_name': month_label,
                'deleted_count': deleted_count,
            },
            message=(
                f"Deleted {deleted_count} expense(s) for {month_label} {year}."
                if deleted_count > 0
                else f"No expenses found for {month_label} {year}."
            ),
        )


# ===========================================================================
# Accounts Department  —  GET/PATCH /mix/accounts_department/
#
#  total_income    = Sum(Mix.charged_amount) for period  (client charges)
#  total_expense   = Sum(Expense.amount) for period
#  total_color_cost= Sum(Bowl.total_cost) for bowls of mixes in period (non-editable)
#  net_profit      = total_income - total_expense - total_color_cost
#
#  Query params:
#    filter_type = 'monthly' (default) | 'yearly'
#    year        = e.g. 2026 (default = current year)
#    month       = e.g. 7   (required when monthly, default = current month)
# ===========================================================================

class AccountsDepartmentView(NewStandardResponseMixin, APIView):
    """
    GET  /mix/accounts_department/?filter_type=monthly&year=2026&month=7
    GET  /mix/accounts_department/?filter_type=yearly&year=2026
    """
    permission_classes = [IsAuthenticated]

    ALLOWED_ROLES = ['owner', 'self_employed']

    def _get_owner(self, user):
        if user.role == 'staff' and hasattr(user, 'staff_profile'):
            return user.staff_profile.main_user
        return user

    def get(self, request):
        user = request.user
        owner = self._get_owner(user)

        if not hasattr(owner, 'role') or owner.role not in self.ALLOWED_ROLES:
            return self.error_response(
                "Access denied. Only owner and self_employed can view accounts department.",
                status_code=403,
            )

        filter_type = request.query_params.get('filter_type', 'monthly').lower()
        if filter_type not in ['monthly', 'yearly']:
            return self.error_response(
                "filter_type must be 'monthly' or 'yearly'.", status_code=400
            )

        now = timezone.now()
        try:
            year = int(request.query_params.get('year', now.year))
        except ValueError:
            return self.error_response("Invalid year format.", status_code=400)

        if filter_type == 'monthly':
            try:
                month = int(request.query_params.get('month', now.month))
            except ValueError:
                return self.error_response("Invalid month format.", status_code=400)

            if not (1 <= month <= 12):
                return self.error_response("Month must be between 1 and 12.", status_code=400)

            data = self._build_monthly_data(owner, year, month)
            return self.success_response(
                data=data,
                message="Monthly accounts department data retrieved successfully.",
            )

        else:
            # Yearly: aggregate all 12 months + per-month breakdown
            yearly_override = AccountsOverride.objects.filter(
                user=owner, filter_type='yearly', year=year, month=None
            ).first()

            yearly_income = Decimal('0.00')
            yearly_expense = Decimal('0.00')
            yearly_color_cost = Decimal('0.00')
            breakdown = []

            for m in range(1, 13):
                m_data = self._build_monthly_data(owner, year, m)
                m_income = Decimal(m_data['total_income'])
                m_expense = Decimal(m_data['total_expense'])
                m_color_cost = Decimal(m_data['total_color_cost'])
                m_net = m_income - m_expense - m_color_cost

                yearly_income += m_income
                yearly_expense += m_expense
                yearly_color_cost += m_color_cost

                breakdown.append({
                    'month': m,
                    'month_name': calendar_month_name[m],
                    'total_income': str(m_income),
                    'total_expense': str(m_expense),
                    'total_color_cost': str(m_color_cost),
                    'net_profit': str(m_net),
                })

            # Apply yearly override if present
            if yearly_override:
                if yearly_override.total_income is not None:
                    yearly_income = yearly_override.total_income
                if yearly_override.total_expense is not None:
                    yearly_expense = yearly_override.total_expense
                if yearly_override.total_color_cost is not None:
                    yearly_color_cost = yearly_override.total_color_cost

            yearly_net = yearly_income - yearly_expense - yearly_color_cost
            data = {
                'id': yearly_override.id if yearly_override else None,
                'filter_type': 'yearly',
                'year': year,
                'total_income': str(yearly_income),
                'total_expense': str(yearly_expense),
                'total_color_cost': str(yearly_color_cost),
                'net_profit': str(yearly_net),
                'monthly_breakdown': breakdown,
            }
            return self.success_response(
                data=data,
                message="Yearly accounts department data retrieved successfully.",
            )

    @transaction.atomic
    def patch(self, request):
        user = request.user
        owner = self._get_owner(user)

        if not hasattr(owner, 'role') or owner.role not in self.ALLOWED_ROLES:
            return self.error_response(
                "Access denied. Only owner and self_employed can edit accounts department.",
                status_code=403,
            )

        filter_type = request.query_params.get('filter_type', 'monthly').lower()
        if filter_type not in ['monthly', 'yearly']:
            return self.error_response("filter_type must be 'monthly' or 'yearly'.", status_code=400)

        now = timezone.now()
        try:
            year = int(request.query_params.get('year', now.year))
        except ValueError:
            return self.error_response("Invalid year format.", status_code=400)

        month = None
        if filter_type == 'monthly':
            try:
                month = int(request.query_params.get('month', now.month))
            except ValueError:
                return self.error_response("Invalid month format.", status_code=400)
            if not (1 <= month <= 12):
                return self.error_response("Month must be between 1 and 12.", status_code=400)

        override, created = AccountsOverride.objects.get_or_create(
            user=owner,
            filter_type=filter_type,
            year=year,
            month=month
        )

        serializer = AccountsOverrideSerializer(override, data=request.data, partial=True)
        if not serializer.is_valid():
            return self.serializer_error_response(serializer.errors)

        serializer.save()

        # Return the updated GET response
        return self.get(request)

    # ──────────────────────────────────────────────────────────
    # Helpers
    # ──────────────────────────────────────────────────────────

    def _get_income(self, owner, year, month):
        """Sum of Mix.charged_amount (what clients were charged) in the period."""
        result = Mix.objects.filter(
            user=owner,
            created_at__year=year,
            created_at__month=month,
        ).aggregate(total=Sum('charged_amount'))
        return result['total'] or Decimal('0.00')

    def _get_expense(self, owner, year, month):
        """Sum of Expense.amount added by the user in the period."""
        result = Expense.objects.filter(
            user=owner,
            created_at__year=year,
            created_at__month=month,
        ).aggregate(total=Sum('amount'))
        return result['total'] or Decimal('0.00')

    def _get_color_cost(self, owner, year, month):
        """Sum of all Bowl.total_cost for mixes created in the period."""
        result = Bowl.objects.filter(
            mix__user=owner,
            mix__created_at__year=year,
            mix__created_at__month=month,
        ).aggregate(total=Sum('total_cost'))
        return result['total'] or Decimal('0.00')

    def _build_monthly_data(self, owner, year, month):
        override = AccountsOverride.objects.filter(
            user=owner, filter_type='monthly', year=year, month=month
        ).first()

        computed_income = self._get_income(owner, year, month)
        computed_expense = self._get_expense(owner, year, month)
        computed_color_cost = self._get_color_cost(owner, year, month)

        income = override.total_income if override and override.total_income is not None else computed_income
        expense = override.total_expense if override and override.total_expense is not None else computed_expense
        color_cost = override.total_color_cost if override and override.total_color_cost is not None else computed_color_cost
        
        net_profit = income - expense - color_cost

        return {
            'id': override.id if override else None,
            'filter_type': 'monthly',
            'year': year,
            'month': month,
            'month_name': calendar_month_name[month],
            'total_income': str(income),
            'total_expense': str(expense),
            'total_color_cost': str(color_cost),
            'net_profit': str(net_profit),
        }

# ===========================================================================
# Accounts Department Detail  —  GET/PATCH/DELETE /mix/accounts_department/<id>/
# ===========================================================================

class AccountsDepartmentDetailView(NewStandardResponseMixin, APIView):
    """
    GET    /mix/accounts_department/<id>/  -> Retrieve a specific manual override record
    PATCH  /mix/accounts_department/<id>/  -> Update the manual override
    DELETE /mix/accounts_department/<id>/  -> Delete the manual override (reverts to computed)
    """
    permission_classes = [IsAuthenticated]
    ALLOWED_ROLES = ['owner', 'self_employed']

    def _get_owner(self, user):
        if user.role == 'staff' and hasattr(user, 'staff_profile'):
            return user.staff_profile.main_user
        return user

    def _get_override(self, request, override_id):
        owner = self._get_owner(request.user)
        try:
            return AccountsOverride.objects.get(id=override_id, user=owner)
        except AccountsOverride.DoesNotExist:
            return None

    def get(self, request, override_id):
        override = self._get_override(request, override_id)
        if not override:
            return self.error_response("Accounts department record not found.", status_code=404)

        serializer = AccountsOverrideSerializer(override)
        data = serializer.data
        data['id'] = override.id
        data['filter_type'] = override.filter_type
        data['year'] = override.year
        data['month'] = override.month

        return self.success_response(
            data=data,
            message="Accounts department record retrieved successfully.",
        )

    @transaction.atomic
    def patch(self, request, override_id):
        override = self._get_override(request, override_id)
        if not override:
            return self.error_response("Accounts department record not found.", status_code=404)

        serializer = AccountsOverrideSerializer(override, data=request.data, partial=True)
        if not serializer.is_valid():
            return self.serializer_error_response(serializer.errors)

        serializer.save()

        # Build response to match
        return self.get(request, override_id)

    @transaction.atomic
    def delete(self, request, override_id):
        override = self._get_override(request, override_id)
        if not override:
            return self.error_response("Accounts department record not found.", status_code=404)

        override.delete()
        return self.success_response(
            message="Accounts department override deleted successfully. Values will revert to auto-computed."
        )
