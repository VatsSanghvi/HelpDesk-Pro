"""
vats/serializers.py  —  HelpDesk Pro v2
DRF serializers — correct app references (vats.models, registration.models).
"""
from rest_framework import serializers
from .forms import level_errors
from .models import Attachment, Category, Subcategory, Ticket, Worknote
from registration.models import User


class UserMinimalSerializer(serializers.ModelSerializer):
    """Compact user info used inside ticket rows."""
    full_name = serializers.SerializerMethodField()

    class Meta:
        model  = User
        fields = ['id', 'full_name', 'email', 'role']

    def get_full_name(self, obj):
        return obj.get_full_name()


class UserSerializer(serializers.ModelSerializer):
    full_name = serializers.SerializerMethodField()

    class Meta:
        model  = User
        fields = [
            'id', 'email', 'first_name', 'last_name', 'full_name',
            'phone_number', 'role', 'is_active', 'date_joined',
        ]
        read_only_fields = ['date_joined']

    def get_full_name(self, obj):
        return obj.get_full_name()


class CategorySerializer(serializers.ModelSerializer):
    ticket_count = serializers.SerializerMethodField()

    class Meta:
        model  = Category
        fields = ['id', 'name', 'ticket_count']

    def get_ticket_count(self, obj):
        return obj.ticket_set.count()


class SubcategorySerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source='category.name', read_only=True)

    class Meta:
        model  = Subcategory
        fields = ['id', 'category', 'category_name', 'name']


class WorknoteSerializer(serializers.ModelSerializer):
    commented_by = UserMinimalSerializer(read_only=True)

    class Meta:
        model  = Worknote
        fields = [
            'id', 'ticket', 'type', 'comment', 'only_it',
            'commented_by', 'created_at',
            'field_name', 'old_value', 'new_value',
        ]
        read_only_fields = ['commented_by', 'created_at']


class AttachmentSerializer(serializers.ModelSerializer):
    """A file on a ticket. `url` gives the file itself, to whoever may see the ticket."""
    uploaded_by = UserMinimalSerializer(read_only=True)
    url         = serializers.HyperlinkedIdentityField(view_name='attachment_open', lookup_field='id')

    class Meta:
        model  = Attachment
        fields = ['id', 'name', 'size', 'url', 'worknote', 'uploaded_by', 'created_at']


class TicketListSerializer(serializers.ModelSerializer):
    """Compact — used for the ticket table (no worknotes loaded)."""
    created_by   = UserMinimalSerializer(read_only=True)
    assigned_to  = UserMinimalSerializer(read_only=True)
    category_name    = serializers.CharField(source='category.name',    read_only=True)
    subcategory_name = serializers.CharField(source='subcategory.name', read_only=True)
    is_sla_breached  = serializers.BooleanField(read_only=True)
    resolution_time_hours = serializers.FloatField(read_only=True)
    first_response_time_hours = serializers.FloatField(read_only=True)

    class Meta:
        model  = Ticket
        fields = [
            'id', 'number', 'title',
            'priority', 'status',
            'category', 'category_name',
            'subcategory', 'subcategory_name',
            'created_by', 'assigned_to',
            'created_at', 'updated_at',
            'due_by', 'resolved_at', 'first_response_at',
            'is_sla_breached', 'resolution_time_hours', 'first_response_time_hours',
            'csat_rating', 'csat_feedback',
        ]
        read_only_fields = fields


class TicketCreateSerializer(serializers.ModelSerializer):
    """
    What a Viewer may set when raising a ticket. Priority, status, assignment,
    SLA dates and CSAT are decided later by the workflow, never by the caller.
    """
    class Meta:
        model  = Ticket
        fields = ['id', 'number', 'title', 'problem_descp', 'category', 'subcategory', 'detail', 'status']
        read_only_fields = ['id', 'number', 'status']
        extra_kwargs = {'category': {'required': True, 'allow_null': False},
                        'subcategory': {'required': True, 'allow_null': False}}

    def validate(self, data):
        errors = level_errors(data['category'], data['subcategory'], data.get('detail'))
        if errors:
            raise serializers.ValidationError(errors)
        return data


class TicketDetailSerializer(serializers.ModelSerializer):
    """Full — used for the ticket detail page (includes worknotes)."""
    created_by   = UserMinimalSerializer(read_only=True)
    assigned_to  = UserMinimalSerializer(read_only=True)
    category_name    = serializers.CharField(source='category.name',    read_only=True)
    subcategory_name = serializers.CharField(source='subcategory.name', read_only=True)
    is_sla_breached  = serializers.BooleanField(read_only=True)
    resolution_time_hours = serializers.FloatField(read_only=True)
    first_response_time_hours = serializers.FloatField(read_only=True)
    age_hours        = serializers.FloatField(read_only=True)
    worknotes        = WorknoteSerializer(source='Worknotes', many=True, read_only=True)
    attachments      = AttachmentSerializer(many=True, read_only=True)

    class Meta:
        model  = Ticket
        fields = [
            'id', 'number', 'title', 'problem_descp',
            'priority', 'status',
            'category', 'category_name',
            'subcategory', 'subcategory_name',
            'created_by', 'assigned_to',
            'created_at', 'updated_at',
            'due_by', 'resolved_at', 'first_response_at',
            'is_sla_breached', 'resolution_time_hours', 'first_response_time_hours', 'age_hours',
            'csat_rating', 'csat_feedback',
            'worknotes', 'attachments',
        ]
        read_only_fields = fields
