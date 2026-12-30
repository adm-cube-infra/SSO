"""Run inside authentik. Only the named Cube recovery flow is managed here."""
import json
import sys

from authentik.root.setup import setup
setup()
import django
django.setup()

from django.db import transaction
from authentik.brands.models import Brand
from authentik.flows.models import Flow, FlowStageBinding
from authentik.policies.expression.models import ExpressionPolicy
from authentik.policies.models import PolicyBinding
from authentik.stages.authenticator_validate.models import AuthenticatorValidateStage
from authentik.stages.email.models import EmailStage
from authentik.stages.identification.models import IdentificationStage
from authentik.stages.prompt.models import Prompt, PromptStage
from authentik.stages.redirect.models import RedirectStage
from authentik.stages.user_write.models import UserWriteStage

# Validation is attached to the password prompt itself. Failed validation must
# block the write, never merely skip an MFA/password stage.
VALIDATE = """
from authentik.core.models import User
u = request.user
fresh = User.objects.filter(pk=u.pk, is_active=True, type='internal').first()
if (not fresh or not fresh.email or fresh.email != u.email or
    fresh.path.startswith('users/cube-archive/') or
    User.objects.filter(email__iexact=fresh.email).count() != 1):
    ak_message('账号或邮箱已变更，请联系管理员。')
    return False
value = request.context['prompt_data']['password']
if not 12 <= len(value) <= 128 or not value.isprintable() or value.strip() != value or value.casefold() == fresh.username.casefold():
    ak_message('请输入 12 至 128 位新密码，不能与用户名相同，首尾不能有空格。')
    return False
return True
"""

# Bound only to the final redirect, evaluated at execution after user-write.
# AuthenticatedSession deletion also removes the underlying Django sessions.
REVOKE = """
from authentik.core.models import AuthenticatedSession
from authentik.flows.models import FlowToken
user = request.context['pending_user']
AuthenticatedSession.objects.filter(user=user).delete()
FlowToken.objects.filter(user=user, flow__slug='cube-recovery').delete()
return True
"""


def managed(model, key, **values):
    return model.objects.update_or_create(name='cube-recovery-' + key, defaults=values)[0]


@transaction.atomic
def install(smtp):
    login = IdentificationStage.objects.get(name='default-authentication-identification')
    brand = Brand.objects.get(default=True)
    for old in (login.recovery_flow, brand.flow_recovery):
        if old and old.slug != 'cube-recovery':
            raise ValueError('已有自定义找回流程，保留原配置')
    flow = Flow.objects.update_or_create(slug='cube-recovery', defaults=dict(
        name='Cube ID 密码找回', title='找回 Cube ID 密码', designation='recovery',
        authentication='require_unauthenticated'))[0]
    identify = managed(IdentificationStage, 'identify', user_fields=['username','email'],
                       pretend_user_exists=True, show_matched_user=False)
    mail = managed(EmailStage, 'email', use_global_settings=False, host=smtp['host'],
                   port=int(smtp['port']), username=smtp['user'], password=smtp['password'],
                   use_tls=smtp['mode'] != 'sink', use_ssl=False, from_address=smtp['sender'],
                   activate_user_on_success=False, token_expiry='minutes=15',
                   template='email/password_reset.html', subject='Cube ID 密码重置',
                   recovery_max_attempts=5, recovery_cache_timeout='minutes=5')
    mfa = managed(AuthenticatorValidateStage, 'mfa', not_configured_action='skip',
                  device_classes=['totp','webauthn','static'], last_auth_threshold='seconds=0')
    prompt = managed(PromptStage, 'password')
    prompt.fields.set([managed(Prompt, key, field_key=key, label=label, type='password',
                               required=True, placeholder=label, order=i)
                       for i,(key,label) in enumerate([('password','新密码（至少 12 位）'),
                                                       ('password_repeat','确认新密码')])])
    prompt.validation_policies.set([managed(ExpressionPolicy,'validate',expression=VALIDATE)])
    write = managed(UserWriteStage, 'write', user_creation_mode='never_create')
    finish = managed(RedirectStage, 'login', mode='static', keep_context=False,
                     target_static='/if/flow/default-authentication-flow/')
    stages = [identify, mail, mfa, prompt, write, finish]
    for i,stage in enumerate(stages,1):
        binding = FlowStageBinding.objects.update_or_create(
            target=flow, order=i*10, defaults=dict(stage=stage, evaluate_on_plan=False,
                                                  re_evaluate_policies=True))[0]
        if stage == finish:
            PolicyBinding.objects.update_or_create(target=binding,order=0,defaults=dict(
                policy=managed(ExpressionPolicy,'revoke',expression=REVOKE),enabled=True))
    if FlowStageBinding.objects.filter(target=flow).count() != len(stages):
        raise ValueError('检测到额外恢复阶段')
    login.recovery_flow = flow
    login.save(update_fields=['recovery_flow'])
    brand.flow_recovery = flow
    brand.save(update_fields=['flow_recovery'])


install(json.load(sys.stdin))
