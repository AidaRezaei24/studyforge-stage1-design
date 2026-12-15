/** Keep one StudyForge controller alive until KUMA closes the Case's stdin. */
public final class EvalMain {
    public static void main(String[] args) throws Exception {
        if (args.length != 1 || !"--eval-session".equals(args[0])) {
            System.err.println("Usage: java -jar my-agent.jar --eval-session");
            System.exit(2);
        }
        // Inherit the pipes directly so only the worker owns JSON framing.
        Process worker = new ProcessBuilder("python", "-u", "-m", "studyforge.eval_session")
                .inheritIO().start();
        Runtime.getRuntime().addShutdownHook(new Thread(worker::destroy));
        System.exit(worker.waitFor());
    }
}
