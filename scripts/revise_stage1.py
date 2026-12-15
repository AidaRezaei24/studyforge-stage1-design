"""Rebuild the expanded UML sheets from the original, graded Stage 1 PDF."""
from io import BytesIO
from pathlib import Path
from subprocess import check_output

from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen.canvas import Canvas

REPORT = Path("StudyForge_Stage1_Project_Design_Report.pdf")
NAVY, TEAL, INK = "#163552", "#006E69", "#243F54"
buffer = BytesIO()
pdf = Canvas(buffer, pagesize=(792, 612))


def text(x, y, value, size=10, color=INK, bold=False, center=False, width=724):
    font = "Helvetica-Bold" if bold else "Helvetica"
    assert pdf.stringWidth(value, font, size) <= width, value
    pdf.setFont(font, size)
    pdf.setFillColor(color)
    (pdf.drawCentredString if center else pdf.drawString)(x, y, value)


def node(x, y, spec):
    name, detail = spec.split("|")
    interface = name.startswith("@")
    color = TEAL if interface else NAVY
    pdf.setStrokeColor(color)
    pdf.setFillColor("#F3F7FA")
    pdf.rect(x, y-18, 182, 36, fill=1)
    pdf.setFillColor(color)
    pdf.rect(x, y, 182, 18, fill=1)
    text(x+91, y+5, name.lstrip("@"), 10.5, "#FFFFFF", True, True, 178)
    text(x+91, y-12, detail, 9.3, center=True, width=178)


def edge(x, y, label):
    # A realization points into the interface on the left.
    pdf.setStrokeColor(INK)
    pdf.setFillColor(INK)
    end = x+88
    if label == "implements":
        pdf.setDash(4, 3)
        pdf.line(x+11, y, end, y)
        pdf.setDash()
        pdf.setFillColor("#FFFFFF")
        pdf.drawPath(polygon([(x,y),(x+11,y+5),(x+11,y-5)]), fill=1)
    else:
        if label.startswith("*"):
            pdf.drawPath(polygon([(x,y),(x+7,y+4),(x+14,y),(x+7,y-4)]), fill=1)
            x += 14
            label = label[1:]
        pdf.line(x,y,end,y)
        pdf.line(end-7,y+4,end,y)
        pdf.line(end-7,y-4,end,y)
        if "/" in label:
            left, label, right = label.split("/")
            text(x+5,y-12,left,9)
            text(end-17,y-12,right,9)
    text((x+end)/2,y+7,label,8.6,center=True,width=end-x-1)


def polygon(points):
    shape = pdf.beginPath()
    shape.moveTo(*points[0])
    for point in points[1:]:
        shape.lineTo(*point)
    shape.close()
    return shape


def sheet(number, page, title, intro, rows, note):
    text(35,574,"EECS 3311    /    STUDYFORGE      •      STAGE 1 DESIGN REVISION",10,TEAL,True)
    text(680,574,"FIG. "+number,11,TEAL,True)
    text(35,537,title,23,NAVY,True)
    text(35,515,intro,10.5)
    height = 414 / len(rows)
    for i, row in enumerate(rows):
        y = 497 - height * (i+.5)
        a, first, b, second, c = row
        node(35,y,a)
        edge(217,y,first)
        node(305,y,b)
        if c:
            edge(487,y,second)
            node(575,y,c)
    text(35,66,note,10,TEAL,True)
    pdf.setStrokeColor("#B4C9CF")
    pdf.line(35,51,757,51)
    text(35,34,"Teal = interface     •     Dashed triangle = realization     •     Solid arrow = association     •     Filled diamond = composition",9)
    text(35,19,"Repeated names refer to the same classifier. Multiplicities appear at the association ends.",9)
    text(730,19,page,10,NAVY,True)
    pdf.showPage()


def roles(contract, pairs):
    return [(contract, "implements", cls, relation, target) for cls, relation, target in pairs]


controller = "StudyController|+ handle(input), confirm(action)"
factory = "CommandFactory|+ create(intent): StudyCommand"
facade = "StudyAgentFacade|+ execute(ctx), resume(sessionId)"
command = "@StudyCommand|+ execute(), undo()"
agent = "AgentOrchestrator|+ run(plan), advance(session)"
planner = "TaskPlanner|+ createPlan(goal, constraints)"
gateway = "@ModelGateway|+ generate(request): ModelResult"
registry = "ToolRegistry|+ get(name), execute(input)"
session = "StudySession|+ transition(event), checkpoint()"
state = "@SessionState|+ enter(session), handle(event)"
strategy = "@LearningActivityStrategy|+ generate(spec, evidence)"
content = "ContentGenerationService|+ select(type), generate(spec)"
bus = "EventBus|+ subscribe(type), publish(event)"
observer = "@DomainObserver|+ update(event)"
verify = "CitationVerifier|+ verify(ids, evidence)"
ingest = "DocumentIngestTool|+ execute(files), validate(file)"
retrieve = "RetrievalTool|+ execute(query, filters)"
remind = "ReminderTool|+ execute(confirmedSlot)"
sheet("2A.1","11a","From a learner request to a planned action",
      "Both interfaces use the same controller. The controller selects a command, and the facade coordinates planning and execution.",[
    ("StudyDeskView|+ submitAction(), showResult()", "0..1/uses/1",controller,"1/creates via/1",factory),
    ("StudyCLI|+ dispatch(args), print(result)", "0..1/uses/1",controller,"1/invokes/0..*",command),
    (factory,"creates",command,"1/carries/1","RequestContext|courseId, intent, confirmation"),
    (facade,"1/routes via/1","IntentRouter|+ classify(request): Intent","0..*/asks/1",gateway),
    (facade,"1/plans via/1",planner,"0..*/asks/1",gateway),
    (facade,"*1/owns/1",agent,"1/uses/1",registry),
    (agent,"1/advances/0..*",session,"1/current/1",state)
], "The facade owns its orchestrator. A session retains exactly one current state across pauses and resumptions.")

sheet("2A.2","11b","Command implementations and receivers",
      "Each command implements execute() and undo(). The right column identifies the receiver used for its main operation.",
      roles(command,[(name+"Command|+ execute(), undo()", "0..*/"+action+"/1", target) for name,action,target in [
          ("ImportMaterial","imports",ingest),("Summarize","requests",facade),("AskQuestion","requests",facade),
          ("CreatePlan","plans via",planner),("GenerateActivity","selects via",content),
          ("ReviewFlashcard","updates via","ReviewScheduler|+ scheduleNext(card, rating)"),
          ("GradeAttempt","submits to","AssessmentService|+ grade(attempt), evaluateFreeText()"),
          ("ScheduleReminder","confirms via",remind),("RunSession","starts via",facade)
      ]]), "GenerateActivityCommand serves cards and quizzes. ReviewFlashcardCommand schedules the next review.")

sheet("2B.1","12a","Content generation and validation",
      "The generation service selects one strategy per request. Retrieval supplies evidence and citation checks precede persistence.",
      [(content,"1/selects/1",strategy,"0..*/checks via/1",verify),
       (strategy,"0..*/retrieves via/1",retrieve,"0..*/queries/1","@VectorIndex|+ search(query), upsert(chunk)"),
       (strategy,"0..*/calls/1",gateway,"","")]+
      roles(strategy,[(name+"Strategy|+ generate(spec, evidence)",action,target) for name,action,target in [
          ("Summary","saves via","SummaryRepository|+ save(summary)"),
          ("GroundedAnswer","saves via","ConversationRepository|+ save(turn)"),
          ("Flashcard","saves via","DeckRepository|+ save(deck)"),
          ("Quiz","checks via","QuizValidator|+ validateCoverage(quiz)"),
          ("AdaptivePractice","selected by","AdaptationService|+ diagnose(), selectStrategy()")
      ]]), "Each concrete strategy must validate the evidence. Quiz coverage is an additional check.")

sheet("2B.2","12b","Tools, ports and infrastructure adapters",
      "The registry resolves named tools. Adapters translate requests at the provider, calendar, index and document boundaries.",
      [(registry,"1/registers/0..*","@Tool|+ execute(input): ToolResult","","")]+
      roles("@Tool|+ execute(input): ToolResult",[
          (ingest,"0..*/selects/1..*","@DocumentExtractor|+ extract(file): Text"),
          (retrieve,"0..*/searches/1","@VectorIndex|+ search(query), upsert(chunk)"),
          (remind,"0..*/calls/1","@CalendarPort|+ createEvent(slot, key)")
      ])+[(port,"implements",adapter,"","") for port,adapter in [
          ("@Repository<T>|+ get(id), save(entity), list()","SQLiteRepository<T>|+ get(id), save(entity), list()"),
          (gateway,"OpenAIModelAdapter|+ generate(request), validate()"),
          ("@CalendarPort|+ createEvent(slot, key)","CalendarAdapter|+ createEvent(slot, key)"),
          ("@VectorIndex|+ search(query), upsert(chunk)","LocalVectorStoreAdapter|+ search(query), upsert(chunk)"),
          ("@DocumentExtractor|+ extract(file): Text","PdfDocumentExtractor|+ extract(file): Text")
      ]], "These are design ports. Stage 2 documents the move to lexical retrieval, local file import and calendar export.")

sheet("2B.3","12c","Typed persistence boundaries",
      "Each repository implements the generic persistence contract for a single root type. T is bound to the class on the right.",
      roles("@Repository<T>|+ get(id), save(entity), list()",[
          (name+"Repository|+ "+method, "1/manages/0..*",entity) for name,method,entity in [
              ("Material","save(material)","Material|id, sourceUri"),
              ("Summary","save(summary)","Summary|id, evidenceIds"),
              ("Conversation","save(turn)","ConversationTurn|question, answer, evidenceIds"),
              ("ConceptGraph","save(graph)","ConceptGraph|version, concepts"),
              ("StudyPlan","save(plan), addActivity()","StudyPlan|goal, deadline, approved"),
              ("Deck","save(deck)","FlashcardDeck|id, cards"),
              ("Quiz","save(quiz)","Quiz|id, questions"),
              ("Attempt","save(attempt)","Attempt|answers, score"),
              ("Progress","getSnapshot(course)","ProgressSnapshot|masteryByTopic, evidenceCount"),
              ("Session","saveCheckpoint(session)",session)
          ]]), "The repository stores roots without owning their lifetime. Composition within each root is shown in Figure 2C.1.")

chunk = "Chunk|id, location, text"
snapshot = "ProgressSnapshot|+ update(event)"
plan = "StudyPlan|+ approve(), addSession()"
quiz = "Quiz|+ startAttempt()"
sheet("2C.1","13a","Domain objects and evidence links",
      "A filled diamond marks a lifecycle owner. Plain references keep retrieved evidence separate from generated content.",[
    ("Course|id, title, + addMaterial()", "*1/contains/0..*", "Material|+ addChunk()", "*1/contains/1..*",chunk),
    ("ConceptGraph|+ addConcept(), addEdge()", "*1/contains/0..*", "Concept|label, confidence","0..*/cites/1..*",chunk),
    ("LearnerProfile|availability, goals","1/uses/0..*",plan,"*1/contains/1..*",session),
    ("FlashcardDeck|+ recordReview()", "*1/contains/1..*", "Flashcard|front, back, dueDate","0..*/cites/1..*",chunk),
    (quiz,"*1/contains/1..*","Question|prompt, rubric","0..*/cites/1..*",chunk),
    (quiz,"1/receives/0..*","Attempt|+ submit(), acceptGrade()","0..*/informs/1",snapshot),
    ("Summary|text, evidenceIds","0..*/cites/1..*",chunk,"",""),
    ("ConversationTurn|question, answer","0..*/cites/1..*",chunk,"","")
], "An attempt records an answer to one quiz. Only accepted results inform mastery projections.")

sheet("2C.2","13b","Session context and concrete states",
      "StudySession is the State context. It delegates each event to its current SessionState and saves the resulting checkpoint.",
      [(agent,"1/advances/0..*",session,"1/current/1",state),
       (agent,"0..*/saves via/1","SessionRepository|+ saveCheckpoint(session)","","")]+
      roles(state,[(name+"State|+ enter(session), handle(event)",role,target) for name,role,target in [
          ("Setup","checks",plan),("Learn","retrieves via",retrieve),("Practice","requests",content),
          ("Review","uses","AssessmentService|+ grade(attempt)"),
          ("Paused","retains","SessionCheckpoint|stepIndex, priorState, progress"),
          ("Complete","publishes via",bus)
      ]]), "PausedState retains the prior step. CompleteState ends the session. Stage 2 consolidates the active phases.")

sheet("2C.3","13c","Observers and service responsibilities",
      "A publisher sends events to the bus. Each registered observer implements update(event) and maintains its own projection.",
      [(bus,"1/notifies/0..*",observer,"","")]+
      roles(observer,[
          ("ProgressProjector|+ update(event)","updates",snapshot),
          ("ReminderSubscriber|+ update(event)","checks",plan),
          ("AuditSubscriber|+ update(event)","records","AuditEntry|eventId, timestamp"),
          ("UIProjectionObserver|+ update(event)","refreshes","StudyDeskView|+ showResult()")
      ])+[
          (planner,"checks via","PlanValidator|+ validate(plan)","checks",plan),
          ("ConceptGraphService|+ extractConcepts(), validateEdges()","checks via",verify,"verifies",chunk),
          ("AdaptationService|+ diagnose(), selectStrategy()","reads via","ProgressService|+ getSnapshot(), getMasteryProfile()","reads",snapshot),
          ("ReviewScheduler|+ scheduleNext(card, rating)","publishes via",bus,"","")
      ], "UI updates, audit records and mastery calculations can change independently of the command that raised the event.")


def build():
    pdf.save()
    buffer.seek(0)
    original = PdfReader(BytesIO(check_output(["git", "show", f"ee6d35a:{REPORT}"])))
    revised = PdfReader(buffer)
    writer = PdfWriter()
    writer.append(original, pages=(0,10))
    writer.append(revised, outline_item="Revised UML class diagrams")
    writer.append(original, pages=(13,len(original.pages)))
    writer.add_metadata({"/Title": "StudyForge | Stage 1 design with revised UML", "/Author": "Aida Rezaei"})
    writer.write(REPORT)


if __name__ == "__main__":
    build()
