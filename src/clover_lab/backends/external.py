"""Attach-only backends. Clover never starts or kills a server it doesn't own."""
from clover_lab.core.models import BackendProbe, RuntimeSettings
from .base import InferenceBackend

class ExternalBackend(InferenceBackend):
    id = 'external'
    display_name = 'External OpenAI-compatible (local)'
    external = True

    def probe(self):
        return BackendProbe(True, self.display_name, detail='Attach to a running local server; connectivity checked on Connect.')

    def compatible(self, model):
        return True

    def build_launch_spec(self, model, settings):
        raise RuntimeError('External servers are not owned by Clover.')

    def health_url(self, settings):
        return self.base_url(settings) + '/v1/models'

    def build_chat_payload(self, system_prompt, user_prompt, generation):
        payload = super().build_chat_payload(system_prompt, user_prompt, generation)
        payload['stream_options'] = {'include_usage': True}
        return payload

class StrataBackend(ExternalBackend):
    id = 'strata'
    default_port = 47831
    display_name = 'Strata (local API)'

    def build_chat_payload(self, system_prompt, user_prompt, generation):
        payload = super().build_chat_payload(system_prompt, user_prompt, generation)
        payload['top_k'] = generation.top_k
        if generation.seed >= 0: payload['seed'] = generation.seed
        return payload


class TandemBackend(ExternalBackend):
    id = 'tandem'
    display_name = 'Tandem (local API)'
    default_port = 47831
    default_window = 16384

    def probe(self):
        return BackendProbe(True, self.display_name, detail="Start a trusted server from the workbench or connect to a running one.")

    def build_chat_payload(self, system_prompt, user_prompt, generation):
        payload = super().build_chat_payload(system_prompt, user_prompt, generation)
        if generation.seed >= 0:
            payload['seed'] = generation.seed
        return payload


class PracticeBackend(ExternalBackend):
    id = 'practice'
    display_name = 'Practice (scripted)'
