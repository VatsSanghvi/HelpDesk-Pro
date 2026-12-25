"""
The REST API: tickets, exports, analytics, categories and people.

  GET  /api/v1/tickets/               paginated, filterable ticket list
  POST /api/v1/tickets/               raise a ticket (Viewer only)
  GET  /api/v1/tickets/<id>/          one ticket and its history
  GET  /api/v1/tickets/export/csv/    the filtered list as CSV
  GET  /api/v1/tickets/export/excel/  the filtered list as Excel
  GET  /api/v1/analytics/dashboard/   headline figures and chart data
  GET  /api/v1/analytics/report/      the same for a range of dates
  GET  /api/v1/categories/            categories
  GET  /api/v1/users/managers/        people a ticket can be assigned to

Who sees what, and what counts as open, on time or late, is decided in
vats/querysets.py and vats/models.py, never here.
"""
import csv
import io
from datetime import datetime, time, timedelta

from django.db.models import Avg, Count, DurationField, ExpressionWrapper, F, Prefetch, Q
from django.db.models.functions import TruncDate
from django.http import HttpResponse
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import generics, permissions, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from registration.models import User
from .exports import HEADERS, csv_text, ticket_row, workbook
from .filters import TicketFilter
from .models import Attachment, Category, Subcategory, Ticket, Worknote
from .querysets import CLOSED_STATUSES, OPEN_STATUSES
from .workflow import raise_ticket
from .serializers import (
    CategorySerializer,
    SubcategorySerializer,
    TicketCreateSerializer,
    TicketDetailSerializer,
    TicketListSerializer,
    UserMinimalSerializer,
    UserSerializer,
)


# ── Permission helpers ────────────────────────────────────────────────────────

class IsAdmin(permissions.BasePermission):
    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.role == 'Admin'


class TicketAccess(permissions.BasePermission):
    """
    Reading follows the role scoping of get_queryset(). Only a Viewer raises a
    ticket, as in the web UI. Status, assignment, deletion and CSAT go through
    the web views, which hold the workflow rules, so the API has no update or
    delete route at all.
    """
    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False
        if request.method == 'POST':
            return request.user.role == 'Viewer'
        return request.method in permissions.SAFE_METHODS


class IsAdminOrManager(permissions.BasePermission):
    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.is_it


# ── Ticket ViewSet ────────────────────────────────────────────────────────────

class TicketViewSet(viewsets.ModelViewSet):
    """Each person gets the tickets they may see: TicketQuerySet.visible_to."""
    permission_classes = [TicketAccess]
    http_method_names  = ['get', 'post', 'head', 'options']
    filterset_class    = TicketFilter
    search_fields      = ['title', 'problem_descp', 'number']
    ordering_fields    = ['created_at', 'updated_at', 'priority', 'status', 'due_by']
    ordering           = ['-created_at']

    def get_queryset(self):
        tickets = Ticket.objects.visible_to(self.request.user).with_names()
        if self.action == 'retrieve':
            history = Worknote.objects.visible_to(self.request.user).select_related('commented_by')
            files = Attachment.objects.visible_to(self.request.user).select_related('uploaded_by')
            tickets = tickets.prefetch_related(Prefetch('Worknotes', history), Prefetch('attachments', files))
        return tickets

    def get_serializer_class(self):
        if self.action == 'create':
            return TicketCreateSerializer
        if self.action == 'retrieve':
            return TicketDetailSerializer
        return TicketListSerializer

    def perform_create(self, serializer):
        serializer.instance = raise_ticket(Ticket(created_by=self.request.user, **serializer.validated_data))

    # ── Exports: the same rows as CSV or Excel, with the list's own filters ───
    def _download(self, content, content_type, extension):
        response = HttpResponse(content, content_type=content_type)
        response['Content-Disposition'] = (
            f'attachment; filename="helpdesk_tickets_{timezone.localdate()}.{extension}"')
        return response

    @action(detail=False, methods=['get'], url_path='export/csv')
    def export_csv(self, request):
        """GET /api/v1/tickets/export/csv/"""
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(HEADERS)
        for ticket in self.filter_queryset(self.get_queryset()):
            writer.writerow([csv_text(value) for value in ticket_row(ticket)])
        # The mark at the start tells Excel the file is UTF-8, so names keep their accents.
        return self._download('\ufeff' + buffer.getvalue(), 'text/csv; charset=utf-8', 'csv')

    @action(detail=False, methods=['get'], url_path='export/excel')
    def export_excel(self, request):
        """GET /api/v1/tickets/export/excel/"""
        return self._download(
            workbook(ticket_row(ticket) for ticket in self.filter_queryset(self.get_queryset())),
            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', 'xlsx')


# ── Analytics ─────────────────────────────────────────────────────────────────

def _managers_with_figures(tickets):
    """(manager, figures) for each manager who has any of these tickets."""
    for manager in User.objects.filter(role='Manager').order_by('first_name'):
        figures = tickets.filter(assigned_to=manager).figures()
        if figures['total']:
            yield manager, figures


def _daily_volume(tickets, days=7):
    """Tickets raised on each of the last `days` local days, by where they stand now."""
    today = timezone.localdate()
    first = today - timedelta(days=days - 1)
    midnight = timezone.make_aware(datetime.combine(first, time.min))
    rows = {row['day']: row for row in (
        tickets.filter(created_at__gte=midnight).order_by().annotate(day=TruncDate('created_at')).values('day').annotate(
            pending=Count('pk', filter=Q(status='Pending')),
            # Pending tickets have their own series, so they are not in this one too.
            open=Count('pk', filter=Q(status__in=[s for s in OPEN_STATUSES if s != 'Pending'])),
            resolved=Count('pk', filter=Q(status__in=CLOSED_STATUSES))))}
    return [{
        'date': (first + timedelta(days=i)).strftime('%a'),
        **{key: rows.get(first + timedelta(days=i), {}).get(key, 0) for key in ('open', 'resolved', 'pending')},
    } for i in range(days)]


class DashboardAnalyticsView(APIView):
    """GET /api/v1/analytics/dashboard/ — headline figures and the dashboard's charts."""
    permission_classes = [IsAdminOrManager]

    def get(self, request):
        tickets = Ticket.objects.visible_to(request.user)
        figures = tickets.figures()
        by_priority = tickets.order_by().values_list('priority').annotate(n=Count('pk'))
        by_category = (tickets.filter(category__isnull=False).order_by().values_list('category__name')
                       .annotate(n=Count('pk')).order_by('-n')[:8])
        return Response({
            'kpis': {
                'total':        figures['total'],
                'open':         figures['open'],
                'resolved':     figures['closed'],
                'pending':      figures['untriaged'],
                'sla_breached': figures['overdue'],
                'on_time_pct':  figures['on_time_pct'],
                'avg_resolution_hours':     figures['avg_resolution'],
                'avg_first_response_hours': figures['avg_first_response'],
                'avg_csat_rating': None if figures['avg_csat'] is None else round(figures['avg_csat'], 2),
            },
            'charts': {
                'daily_volume':       _daily_volume(tickets),
                'priority_dist':      dict(by_priority),
                'category_breakdown': [{'name': name, 'count': n} for name, n in by_category],
                'team_workload': [
                    {'name': manager.get_full_name(), 'total': f['total'], 'open': f['open'], 'resolved': f['closed']}
                    for manager, f in _managers_with_figures(tickets)
                ] if request.user.role == 'Admin' else [],
            },
        })


class ReportAnalyticsView(APIView):
    """
    GET /api/v1/analytics/report/?start=2026-01-01&end=2026-03-31
    Tickets raised in a range of local dates, 30 days by default. Compliance is
    the share of finished tickets that met their deadline.
    """
    permission_classes = [IsAdminOrManager]

    @staticmethod
    def _day(text, fallback):
        try:
            return parse_date(text or '') or fallback
        except ValueError:          # a date that does not exist, like 2026-02-30
            return fallback

    def get(self, request):
        today = timezone.localdate()
        end = self._day(request.query_params.get('end'), today)
        start = self._day(request.query_params.get('start'), end - timedelta(days=30))
        moment = lambda day: timezone.make_aware(datetime.combine(day, time.min))
        tickets = Ticket.objects.visible_to(request.user).filter(
            created_at__gte=moment(start), created_at__lt=moment(end + timedelta(days=1)))
        figures = tickets.figures()

        taken = ExpressionWrapper(F('resolved_at') - F('created_at'), output_field=DurationField())
        by_category = (tickets.filter(resolved_at__isnull=False, category__isnull=False).order_by()
                       .values_list('category__name').annotate(taken=Avg(taken)).order_by('category__name'))
        return Response({
            'date_range': {'start': start.isoformat(), 'end': end.isoformat()},
            'summary': {
                'total': figures['total'], 'open': figures['open'], 'resolved': figures['closed'],
                'sla_breached': figures['overdue'], 'finished_late': figures['late'], 'compliance_pct': figures['on_time_pct'],
            },
            'resolution_by_category': [
                {'category': name, 'avg_hours': round(gap.total_seconds() / 3600, 1)} for name, gap in by_category],
            'sla_compliance': [{
                'manager': manager.get_full_name(), 'total': f['total'], 'on_time': f['on_time'],
                'finished_late': f['late'], 'overdue': f['overdue'], 'compliance_pct': f['on_time_pct'],
            } for manager, f in _managers_with_figures(tickets)] if request.user.role == 'Admin' else [],
        })


# ── Category ViewSet ──────────────────────────────────────────────────────────

class CategoryViewSet(viewsets.ReadOnlyModelViewSet):
    """GET /api/v1/categories/ — read-only (creates still go through admin/web UI)"""
    queryset         = Category.objects.all()
    serializer_class = CategorySerializer
    permission_classes = [permissions.IsAuthenticated]

    @action(detail=True, methods=['get'])
    def subcategories(self, request, pk=None):
        category = self.get_object()
        subs = SubcategorySerializer(
            Subcategory.objects.filter(category=category), many=True
        )
        return Response(subs.data)


# ── User Views ────────────────────────────────────────────────────────────────

class ManagerListView(generics.ListAPIView):
    """
    GET /api/v1/users/managers/
    Returns only active Managers — used to populate the "Assign to" dropdown
    without loading ALL users.
    """
    serializer_class   = UserMinimalSerializer
    permission_classes = [IsAdminOrManager]

    def get_queryset(self):
        return User.objects.managers()


class CurrentUserView(APIView):
    """GET /api/v1/users/me/"""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        return Response(UserSerializer(request.user).data)
