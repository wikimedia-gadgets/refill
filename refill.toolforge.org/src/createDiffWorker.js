export default function createDiffWorker() {
	return new Worker( new URL( './diff.worker.js', import.meta.url ) );
}
