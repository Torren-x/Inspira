from PySide6.QtCore import QObject, Signal

from app.api_client import analyze_image, ARK_BASE_URL


class AnalyzeWorker(QObject):
    """Background worker for AI image analysis. Reusable across pages."""
    finished = Signal(int, object)

    def __init__(self, image_id: int, image_path: str, api_key: str,
                 endpoint_id: str, system_prompt: str = "",
                 base_url: str = ARK_BASE_URL):
        super().__init__()
        self.image_id = image_id
        self.image_path = image_path
        self.api_key = api_key
        self.endpoint_id = endpoint_id
        self.system_prompt = system_prompt
        self.base_url = base_url

    def run(self):
        try:
            result = analyze_image(
                self.image_path, self.api_key, self.endpoint_id,
                system_prompt=self.system_prompt, base_url=self.base_url,
            )
            self.finished.emit(self.image_id, result)
        except Exception as e:
            self.finished.emit(self.image_id, str(e))
