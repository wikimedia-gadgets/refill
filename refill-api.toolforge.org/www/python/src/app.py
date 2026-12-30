import json
import time
from collections import OrderedDict

import mwparserfromhell
from flask import Flask, Response, abort, request, url_for  # noqa: F401
from flask_cors import CORS
from flask_restx import Api, Resource, fields
from kombu.exceptions import OperationalError
from pywikibot.exceptions import IsRedirectPageError, NoPageError
from redis.exceptions import RedisError
from refill import taskstatus
from refill.tasks import TASK_MAPPING, fixWikipage
from refill.utils.workload import (
    MAX_REQUEST_BYTES,
    WorkloadLimitError,
    check_text_size,
    check_work_items,
)
from werkzeug.middleware.proxy_fix import ProxyFix

# Workers skip tasks that have waited longer than this, so an outage does not leave a backlog of tasks nobody is waiting for.
TASK_EXPIRES_SECONDS = 60 * 60

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_REQUEST_BYTES
app.config.SWAGGER_UI_DOC_EXPANSION = "list"
app.config.SWAGGER_UI_JSONEDITOR = True
app.wsgi_app = ProxyFix(app.wsgi_app)
CORS(app)
api = Api(
    app,
    title="reFill 2",
    description="A set of APIs to interact with reFill, the citation-fixer",
)


@api.errorhandler(RedisError)
@api.errorhandler(OperationalError)
def unavailable_backend(error):
    message = "Task service temporarily unavailable"
    if request.method == "POST":
        message += (
            "; the submission may already have been accepted. Avoid immediate retry."
        )
    return {"message": message}, 503


taskInfoModel = api.model(
    "taskInfo",
    OrderedDict(
        [
            (
                "taskName",
                fields.String(
                    required=True,
                    description="Name of the submitted task",
                    example="doSomething",
                ),
            ),
            (
                "taskId",
                fields.String(
                    required=True,
                    description="ID of the created task",
                    example="942b3fb5-fe63-49cd-9b6d-230c36070d8f",
                ),
            ),
        ]
    ),
)

taskResponseModel = api.inherit(
    "taskResponse",
    taskInfoModel,
    OrderedDict(
        [
            (
                "statusUrl",
                fields.String(
                    required=True,
                    description="URL to receive the status of the task",
                    example="/status/doSomething/942b3fb5-fe63-49cd-9b6d-230c36070d8f",
                ),
            ),
            (
                "statusStreamUrl",
                fields.String(
                    description="URL to receive a stream of the task status",
                    example="/statusStream/doSomething/942b3fb5-fe63-49cd-9b6d-230c36070d8",
                ),
            ),
        ]
    ),
)

taskStateModel = api.model(
    "taskState",
    OrderedDict(
        [
            (
                "state",
                fields.String(
                    required=True,
                    description="Celery state of the job",
                    example="STARTED",
                ),
            ),
            (
                "info",
                fields.Raw(
                    required=True,
                    description="Data related to its execution",
                ),
            ),
        ]
    ),
)

preferencesModel = api.model(
    "preferences",
    {
        "dateFormat": fields.Raw(
            description="Default format to use for dates",
            default={
                "en": "mdy",
            },
            example={
                "en": "mdy",
            },
        ),
        "addAccessDates": fields.Boolean(
            description="Add access dates for citations",
            default=False,
        ),
    },
)

fixWikipageModel = api.model(
    "fixWikipage",
    {
        "page": fields.String(
            required=True,
            description="Title of the page",
            example="Device 6",
        ),
        "code": fields.String(
            description="Language code or other identifier of the wiki",
            default="en",
            example="en",
        ),
        "fam": fields.String(
            description="The wiki family",
            default="wikipedia",
            example="wikipedia",
        ),
        "wikicode": fields.String(
            description="The wikicode. If not specified, content will be fetched from the actual page.",
            default="",
            example="<ref>https://www.theverge.com/2013/10/17/4844472/device-6-iphone-ipad-report</ref>",
        ),
        "preferences": fields.Nested(
            description="User preferences",
            model=preferencesModel,
        ),
    },
)


def set_defaults(model, payload):
    for field, info in model.items():
        if isinstance(info, fields.Nested):
            nested = payload.setdefault(field, {})
            if not isinstance(nested, dict):
                abort(400, description=f"{field} must be an object")
            set_defaults(info.model, nested)
        elif field not in payload and info.default is not None:
            payload[field] = info.default


def task_info(state, info):
    if state == "FAILURE" and isinstance(info, Exception):
        if isinstance(info, IsRedirectPageError):
            code = "redirect"
        elif isinstance(info, NoPageError):
            code = "missing-page"
        else:
            code = "unexpected"
        return {"error": {"code": code, "type": type(info).__name__}}
    if isinstance(info, Exception):
        # Celery stores an exception as the result of a revoked or expired task.
        return None
    return dict(info) if isinstance(info, dict) else info


@api.route("/fixWikipage", methods=["post"])
class FixWikipage(Resource):
    @api.expect(fixWikipageModel)
    @api.marshal_with(taskResponseModel, code=202)
    def post(self, **kwargs):
        """Fix a wiki page

        When called, this API fires off a task to fix the citations on a
        wiki page. In order to fetch the page, the `fam` and `code`
        parameters are sent to pywikibot to identify the wiki.

        Optionally, `wikicode` may be specified to supply an alternative
        version of the page for the tool to use. Contents will be fetched
        from the wiki if this field is not specified.

        See https://phabricator.wikimedia.org/diffusion/PWBC/browse/master/pywikibot/families
        for a full list of supported wiki families and codes.
        """
        submitted = api.payload
        if not isinstance(submitted, dict):
            abort(400, description="Request body must be an object")
        payload = {
            field: submitted[field] for field in fixWikipageModel if field in submitted
        }
        if payload.get("wikicode") is False:
            # The current UI sends false when using the wiki's text.
            payload["wikicode"] = ""
        if isinstance(payload.get("preferences"), dict):
            payload["preferences"] = {
                field: payload["preferences"][field]
                for field in preferencesModel
                if field in payload["preferences"]
            }
        set_defaults(fixWikipageModel, payload)

        for field in ("page", "code", "fam"):
            if not isinstance(payload.get(field), str) or not payload[field].strip():
                abort(400, description=f"{field} must be a nonempty string")
        if not isinstance(payload["wikicode"], str):
            abort(400, description="wikicode must be a string")
        if not isinstance(payload["preferences"]["addAccessDates"], bool):
            abort(400, description="addAccessDates must be a boolean")
        formats = payload["preferences"]["dateFormat"]
        if not isinstance(formats, dict) or any(
            not isinstance(value, str) or value not in {"mdy", "dmy", "numeric"}
            for value in formats.values()
        ):
            abort(400, description="dateFormat must map wiki languages to date formats")
        payload["preferences"]["dateFormat"] = {
            **preferencesModel["dateFormat"].default,
            **formats,
        }
        try:
            check_text_size(payload["wikicode"])
            if payload["wikicode"]:
                check_work_items(mwparserfromhell.parse(payload["wikicode"]))
        except WorkloadLimitError as error:
            abort(413, description=str(error))
        except UnicodeEncodeError:
            abort(400, description="wikicode must contain valid Unicode")

        result = fixWikipage.apply_async(
            kwargs=payload,
            # Celery includes this representation in events and structured logs.
            kwargsrepr="{<submission redacted>}",
            expires=TASK_EXPIRES_SECONDS,
        )
        task_name = "fixWikipage"
        response = {
            "taskName": task_name,
            "taskId": result.id,
            "statusUrl": url_for("status", taskName=task_name, taskId=result.id),
            "statusStreamUrl": url_for(
                "status_stream", taskName=task_name, taskId=result.id
            ),
        }, 202

        return response


@api.route("/status/<string:taskName>/<string:taskId>", methods=["get"])
class Status(Resource):
    @api.marshal_with(taskStateModel)
    def get(self, taskName, taskId):
        """Retrieve status of a submitted task

        This API can be used to check the status of a task. You may
        want to looks at `statusStream` which returns a JSON stream
        of the current status of a task.
        """
        if taskName not in TASK_MAPPING:
            abort(400)

        result = TASK_MAPPING[taskName].AsyncResult(taskId)
        snapshot = taskstatus.task_snapshot(result)
        if snapshot is None:
            abort(404)
        state, info = snapshot
        return {"state": state, "info": task_info(state, info)}


@api.route("/statusStream/<string:taskName>/<string:taskId>", methods=["get"])
class StatusStream(Resource):
    @api.response(200, "Success (stream)", [taskStateModel])
    def get(self, taskName, taskId):
        """Retrieve status stream of a submitted task

        This API returns a JSON stream of the current status of
        a task, with a indefinitely-long list of objects. It
        lasts for at most 20 seconds, and you will need to make
        another request to continue, in case the task has not
        finished. Note that `origWikicode` will be sent at most
        once in `info` in a stream.

        [Oboe.js](http://oboejs.com/) may be used to decode the
        stream in real time.
        """
        if taskName not in TASK_MAPPING:
            abort(400)

        result = TASK_MAPPING[taskName].AsyncResult(taskId)
        initial = taskstatus.task_snapshot(result)
        if initial is None:
            abort(404)

        def generate():
            yield "["
            snapshot = initial
            sent_once = set()
            for _ in range(20):
                if snapshot is None:
                    yield json.dumps(
                        {
                            "state": "FAILURE",
                            "info": {"error": {"code": "task-unavailable"}},
                        }
                    ) + ","
                    break
                state, raw_info = snapshot
                info = task_info(state, raw_info)
                if not isinstance(info, dict):
                    info = {}
                for field in ("origWikicode", "wikipage"):
                    if field in sent_once:
                        info.pop(field, None)
                    elif field in info and info[field] is not None:
                        sent_once.add(field)

                yield json.dumps({"state": state, "info": info}) + ","
                if state in {"SUCCESS", "FAILURE", "REVOKED"}:
                    break
                time.sleep(1)
                try:
                    snapshot = taskstatus.task_snapshot(result)
                except (RedisError, OperationalError):
                    # Headers may already have been sent. End this stream
                    # normally so clients can reconnect without losing the task.
                    break

            yield '{"flag": "END"}]'

        return Response(
            generate(),
            content_type="application/json",
            headers={"X-Accel-Buffering": "no"},
        )
