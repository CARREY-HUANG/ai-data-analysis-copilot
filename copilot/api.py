from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import JSONResponse
from starlette.requests import Request

from .analysis import AnalysisError, execute_plan, parse_dataset
from .models import AnalysisResult, AnalyzeRequest, AskRequest, DatasetProfile, DatasetRequest
from .planner import LLMPlanner, Planner, PlannerUnavailable
from .scenario import ScenarioRequest, ScenarioResult, execute_scenarios

app = FastAPI(title="AI Data Analysis Copilot", version="0.2.0")


def get_planner() -> Planner:
    return LLMPlanner.from_env()


@app.exception_handler(AnalysisError)
async def analysis_error(request: Request, exc: AnalysisError):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


@app.exception_handler(PlannerUnavailable)
async def planner_error(request: Request, exc: PlannerUnavailable):
    return JSONResponse(status_code=503, content={"detail": str(exc)})


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/profile", response_model=DatasetProfile)
def profile(request: DatasetRequest):
    return parse_dataset(request.csv_text).profile


@app.post("/analyze", response_model=AnalysisResult)
def analyze(request: AnalyzeRequest):
    return execute_plan(parse_dataset(request.csv_text), request.plan)


@app.post("/ask", response_model=AnalysisResult)
def ask(request: AskRequest, planner: Planner = Depends(get_planner)):
    dataset = parse_dataset(request.csv_text)
    try:
        plan = planner.plan(request.question, dataset.profile)
        return execute_plan(dataset, plan)
    except AnalysisError:
        raise HTTPException(status_code=422, detail="Question produced an unsupported plan") from None


@app.post("/scenarios", response_model=ScenarioResult)
def scenarios(request: ScenarioRequest):
    return execute_scenarios(parse_dataset(request.csv_text), request.plan)
