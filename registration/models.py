from django.conf import settings
from django.db import models
from django.contrib.auth.base_user import BaseUserManager
from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin
from django.utils import timezone
from django.urls import reverse
from django.utils.translation import gettext_lazy as _

class UserManager(BaseUserManager):
    """
    Custom user model manager where email is the unique identifiers
    for authentication instead of usernames.
    """
    def create_user(self, first_name, last_name, email, password, **extra_fields):
        """
        Create and save a User with the given first name, last name, email and password.
        """
        if not first_name:
            raise ValueError('Users must have a first name')
        if not email:
            raise ValueError('Users must have an email address')

        user = self.model(
            email=self.normalize_email(email),
            first_name=first_name.strip(),
            last_name=(last_name or '').strip(),        # some people have one name
            **extra_fields
        )
        user.set_password(password)
        user.save()
        return user

    def create_superuser(self, first_name, last_name, email, password, **extra_fields):
        """
        Create and save a SuperUser with the given first name, last name, email and password.
        """
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('is_active', True)

        if extra_fields.get('is_staff') is not True:
            raise ValueError(_('Superuser must have is_staff=True.'))
        if extra_fields.get('is_superuser') is not True:
            raise ValueError(_('Superuser must have is_superuser=True.'))
        return self.create_user(first_name, last_name, email, password, **extra_fields)

    def get_by_natural_key(self, email):
        """Who is signing in. Sarah@Company.com is sarah@company.com, unless both have an account."""
        matches = self.filter(email__iexact=email)
        person = matches.filter(email=email).first() or matches.first()
        if person is None:
            raise self.model.DoesNotExist
        return person

    def managers(self):
        """The people a ticket can be assigned to. Someone who has left keeps their past tickets but gets no new ones."""
        return self.filter(role='Manager', is_active=True)

    def admins(self):
        """The people who hear about new tickets and held emails."""
        return self.filter(role='Admin', is_active=True)


class User(AbstractBaseUser, PermissionsMixin):
    role_choice = (
        ("Admin","Admin"),
        ("Manager","Manager"),
        ("Viewer","Viewer")
    )
    
    email           = models.EmailField(_('Email Address'), max_length=255, unique=True)
    first_name      = models.CharField(_('First Name'), max_length=30)
    last_name       = models.CharField(_('Last Name'), max_length=30, blank=True)
    phone_number    = models.CharField(_("Phone Number"), max_length=10,null=True,blank=True)
    is_active       = models.BooleanField(_('Active'), default=True)
    is_staff        = models.BooleanField(_('Staff'), default=False)
    date_joined     = models.DateTimeField(_('Date Joined'), default=timezone.now)
    role = models.CharField(_("Role"), max_length=50,choices=role_choice,null=True,blank=True)
    # The customer organisation this contact belongs to. Drives which SLA
    # policy their tickets get. Set by an Admin only, never by the user.
    customer = models.ForeignKey(
        "vats.Customer", verbose_name=_("Customer"), related_name="contacts",
        on_delete=models.SET_NULL, null=True, blank=True,
    )
    


    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['first_name', 'last_name']

    objects = UserManager()

    class Meta:
        verbose_name = _('User')
        verbose_name_plural = _('Users')

    def __str__(self):
        return self.email

    def get_full_name(self):
        """'Sarah Chen', from names typed in any casing."""
        names = (self.first_name.strip(), self.last_name.strip())
        return ' '.join(name[0].upper() + name[1:] for name in names if name)

    def get_short_name(self):
        return self.first_name

    @property
    def is_it(self):
        """On the IT team, as opposed to someone who only raises tickets."""
        return self.role in ('Admin', 'Manager')

    @property
    def whatsapp_url(self):
        """Opens a WhatsApp chat with this person, or None without a phone number."""
        digits = ''.join(c for c in self.phone_number or '' if c.isdigit())
        return f'https://wa.me/{settings.PHONE_COUNTRY_CODE}{digits}' if digits else None

    def get_absolute_url(self):
        return reverse("user_detail", kwargs={"pk": self.pk})
