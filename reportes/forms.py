# reportes/forms.py
"""Formulario «Enviar reporte por correo» — W20 (ampliación)."""
import re

from django import forms
from django.core.exceptions import ValidationError
from django.core.validators import validate_email

from . import exports

FORMATO_CHOICES = [
    ('pdf',   'PDF (.pdf)'),
    ('excel', 'Excel (.xlsx)'),
    ('csv',   'CSV (.csv)'),
]


class EnviarReporteForm(forms.Form):
    """Destinatarios, formato y mensaje opcional del correo con el reporte."""

    destinatarios = forms.CharField(
        label='Para', max_length=600,
        widget=forms.TextInput(attrs={
            'placeholder': 'contador@empresa.com, socio@empresa.com',
            'autocomplete': 'email', 'inputmode': 'email'}),
        help_text='Separa varios correos con coma.')
    formato = forms.ChoiceField(label='Formato del adjunto', choices=FORMATO_CHOICES,
                                initial='pdf')
    asunto = forms.CharField(label='Asunto', max_length=120, required=False)
    mensaje = forms.CharField(label='Mensaje (opcional)', max_length=1000,
                              required=False,
                              widget=forms.Textarea(attrs={'rows': 3}))
    copia_para_mi = forms.BooleanField(label='Enviarme una copia', required=False)

    def __init__(self, *args, max_destinatarios: int = 5, **kwargs):
        self.max_destinatarios = max_destinatarios
        super().__init__(*args, **kwargs)

    def clean_destinatarios(self) -> list:
        crudos = [c.strip() for c in re.split(r'[,;\s]+', self.cleaned_data['destinatarios'])]
        correos = []
        for correo in filter(None, crudos):
            try:
                validate_email(correo)
            except ValidationError:
                raise ValidationError(f'«{correo}» no es un correo válido.')
            if correo.lower() not in (c.lower() for c in correos):
                correos.append(correo)
        if not correos:
            raise ValidationError('Escribe al menos un correo.')
        if len(correos) > self.max_destinatarios:
            raise ValidationError(
                f'Máximo {self.max_destinatarios} destinatarios por envío.')
        return correos

    def clean_asunto(self) -> str:
        # Un salto de línea en el asunto rompería la cabecera del correo.
        return ' '.join(self.cleaned_data['asunto'].split())

    def clean_formato(self) -> str:
        formato = self.cleaned_data['formato']
        if formato not in exports.FORMATOS:
            raise ValidationError('Formato no válido.')
        return formato
