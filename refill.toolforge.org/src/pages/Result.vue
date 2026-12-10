<template>
	<v-col
		id="main-content"
		lg="8"
		offset-lg="2"
		xl="6"
		offset-xl="3"
		align-self="start">
		<h1>{{ msg( 'result' ) }}</h1>

		<v-card class="progress-card">
			<v-card-text>
				<div class="icon-wrapper">
					<v-progress-circular
						v-if="!loaded || running"
						indeterminate
						color="primary"
					/>
					<v-icon v-else-if="state === 'PENDING'">
						hourglass_empty
					</v-icon>
					<v-icon v-else-if="state === 'SUCCESS'" class="successful">
						done
					</v-icon>
					<v-icon v-else-if="state === 'FAILURE'" class="unsuccessful">
						error
					</v-icon>
					<v-icon v-else-if="state === 'REVOKED'" class="unsuccessful">
						cancel
					</v-icon>
					<v-icon v-else-if="state === 'BACKEND_ERROR'" class="unsuccessful">
						cloud_off
					</v-icon>
					<v-icon v-else>
						help
					</v-icon>
				</div>
				<div v-if="loaded" class="progress-wrapper">
					{{ msg( 'state-' + state ) }}
					<div v-if="state !== 'SUCCESS'" class="progress-description">
						{{ state === 'FAILURE' ? failureDescription : msg( 'state-' + state + '-description' ) }}
					</div>
					<div v-if="state === 'PROGRESS' && wikicode" class="progress-description">
						{{ msg( 'result-partial' ) }}
					</div>
				</div>
			</v-card-text>
			<v-progress-linear
				v-if="loaded"
				:model-value="progressBar"
				color="primary"
				class="mt-0" />
		</v-card>

		<div v-if="loaded">
			<v-card v-if="errors.length > 0">
				<v-card-text>
					{{ msg( 'errors' ) }}
				</v-card-text>
			</v-card>

			<!-- eslint-disable vue/no-v-html -->
			<div
				v-if="hasDiff"
				v-html="diff" />
			<!-- eslint-enable vue/no-v-html -->
			<label for="result-wikicode">{{ msg( 'result-wikicode' ) }}</label>
			<v-textarea
				id="result-wikicode"
				v-model="wikicode"
				:readonly="state !== 'SUCCESS'"
				rows="10"
			/>

			<ChangeDetails
				ref="changeDialog"
				:changes="changes"
				:task-name="taskName"
				:task-id="taskId" />
			<ErrorDetails ref="errorDialog" :errors="errors" />

			<v-alert
				v-if="state === 'SUCCESS' && nfcWarningLine"
				id="result-nfc-warning"
				type="warning"
				role="alert">
				{{ msg( 'result-nfc-warning', nfcWarningLine ) }}
			</v-alert>
			<v-card class="action-card">
				<v-card-actions>
					<span class="tip">{{ msg( 'chancetoreview' ) }}</span>
					<v-spacer />
					<v-btn
						id="preview-and-save-btn"
						color="#4169E1"
						variant="flat"
						rounded="lg"
						:disabled="!canSave"
						@click="savePage">
						{{ msg( 'previewandsave' ) }}
					</v-btn>
					<v-btn
						id="show-task-info-btn"
						:aria-label="msg( 'taskinfo' )"
						:aria-expanded="showTaskInfo"
						aria-controls="result-task-info"
						icon
						@click="showTaskInfo = !showTaskInfo">
						<v-icon>keyboard_arrow_down</v-icon>
					</v-btn>
				</v-card-actions>
				<v-slide-y-transition>
					<v-card-text v-show="showTaskInfo" id="result-task-info">
						<h2>{{ msg( 'taskinfo' ) }}</h2>
						<ul>
							<li>{{ msg( 'taskinfo-name' ) }}: {{ taskName }}</li>
							<li>{{ msg( 'taskinfo-id' ) }}: {{ taskId }}</li>
							<li>{{ msg( 'taskinfo-state' ) }}: {{ state }}</li>
							<li>{{ msg( 'taskinfo-percentage' ) }}: {{ percentage }}</li>
							<li>{{ msg( 'taskinfo-running' ) }}: {{ running }}</li>
							<li id="target-url">
								{{ msg( 'taskinfo-submiturl' ) }}: {{ wikiAction }}
							</li>
						</ul>
					</v-card-text>
				</v-slide-y-transition>
			</v-card>
		</div>
		<form
			ref="form"
			class="fake-editform"
			name="editform"
			method="post"
			:action="wikiAction"
			target="_blank">
			<textarea
				id="wpTextbox1"
				name="wpTextbox1"
				:value="wikicode" />
			<input
				type="hidden"
				name="wpAutoSummary"
				value="fakehash">
			<input
				type="hidden"
				name="wpSummary"
				:value="summary">
			<input
				type="hidden"
				name="wpStarttime"
				:value="startTime">
			<input
				type="hidden"
				name="wpEdittime"
				:value="editTime">
			<input
				type="hidden"
				name="wpDiff"
				value="Show changes">
			<input
				type="hidden"
				name="wpWatchthis"
				value="n">
			<input
				type="hidden"
				name="wpUltimateParam"
				value="1">
		</form>
	</v-col>
</template>

<script>
import oboe from 'oboe';
import { WikEdDiff } from 'wdiff';
import URI from 'urijs';
import { markRaw } from 'vue';
import ChangeDetails from '../components/ChangeDetails';
import ErrorDetails from '../components/ErrorDetails';

const terminal = new Set( [ 'SUCCESS', 'FAILURE', 'REVOKED' ] );

export default {
	components: {
		ChangeDetails,
		ErrorDetails
	},
	data() {
		return {
			loaded: false,
			running: false,
			state: 'UNKNOWN',
			percentage: 0,
			stepPercentage: 0,
			taskName: 'unknown',
			taskId: '',
			task: {},
			errors: [],
			changes: [],
			wikicode: null,
			markedWikicode: null,
			origWikicode: null,
			diff: '',
			summary: '',
			startTime: '',
			editTime: '',
			wikiAction: '',
			showTaskInfo: false,
			activeStream: null,
			changeClickHandler: null,
			errorClickHandler: null
		};
	},
	computed: {
		progressBar() {
			return this.stepPercentage * 100;
		},
		hasDiff() {
			return this.origWikicode !== null && this.wikicode !== null;
		},
		nfcWarningLine() {
			if ( typeof this.wikicode !== 'string' || this.wikicode === this.wikicode.normalize( 'NFC' ) ) {
				return 0;
			}
			return this.wikicode.split( /\r\n|\r|\n/ ).findIndex( ( line ) => line !== line.normalize( 'NFC' ) ) + 1;
		},
		canSave() {
			return this.state === 'SUCCESS' && this.hasDiff && !this.nfcWarningLine && Boolean( this.wikiAction );
		},
		failureDescription() {
			const error = ( this.task.info && this.task.info.error ) || {};
			if ( [ 'redirect', 'missing-page', 'task-unavailable' ].includes( error.code ) ) {
				return this.msg( 'task-error-' + error.code );
			}
			if ( error.code === 'unexpected' && typeof error.type === 'string' && error.type ) {
				return this.msg( 'task-error-unexpected', error.type, this.taskId );
			}
			return this.msg( 'task-error-unknown', this.taskId );
		}
	},
	methods: {
		stopStream() {
			const active = this.activeStream;
			this.activeStream = null;
			if ( active ) {
				active.abort();
			}
		},
		fetchData() {
			this.stopStream();
			Object.assign( this, this.$options.data.call( this ), {
				changeClickHandler: this.changeClickHandler,
				errorClickHandler: this.errorClickHandler
			} );
			this.taskId = this.$route.params.taskId;
			this.taskName = this.$route.params.taskName;
			this.streamData();
		},
		streamData() {
			const stream = oboe( {
				url: this.$config.api + '/statusStream/' + encodeURIComponent( this.taskName ) +
					'/' + encodeURIComponent( this.taskId )
			} );
			this.activeStream = markRaw( stream );
			let receivedFrame = false;
			stream.start( ( status ) => {
				if ( this.activeStream === stream && status === 404 ) {
					this.stopStream();
					this.updateResult( { state: 'FAILURE', info: { error: { code: 'task-unavailable' } } } );
				}
			} ).node( '{state info}', ( node ) => {
				if ( this.activeStream !== stream || terminal.has( this.state ) ) {
					return;
				}
				receivedFrame = true;
				this.updateResult( node );
			} ).done( () => {
				if ( this.activeStream !== stream ) {
					return;
				}
				this.activeStream = null;
				if ( !receivedFrame ) {
					this.markBackendError();
				} else if ( !terminal.has( this.state ) ) {
					this.streamData();
				}
			} ).fail( () => {
				if ( this.activeStream === stream ) {
					this.activeStream = null;
					this.markBackendError();
				}
			} );
		},
		markBackendError() {
			this.loaded = true;
			this.running = false;
			this.state = 'BACKEND_ERROR';
		},
		updateResult( node ) {
			const info = node.info || {};
			this.loaded = true;
			this.task = node;
			this.state = node.state;
			this.running = this.state === 'PROGRESS' || this.state === 'STARTED';
			if ( this.state === 'SUCCESS' ) {
				this.percentage = 1;
				this.stepPercentage = 1;
			} else if ( info.overall ) {
				const transform = info.transforms && info.transforms[ info.overall.currentTransform ];
				const step = transform && transform.percentage;
				this.stepPercentage = Number.isFinite( step ) ? step : 0;
				this.percentage = Number.isFinite( info.overall.percentage ) ? info.overall.percentage : 0;
			}

			if ( typeof info.wikicode === 'string' ) {
				this.wikicode = info.wikicode;
				this.markedWikicode = typeof info.markedWikicode === 'string' ?
					info.markedWikicode : info.wikicode;
			}
			if ( typeof info.origWikicode === 'string' ) {
				this.origWikicode = info.origWikicode;
			}
			if ( Array.isArray( info.changes ) ) {
				this.changes = info.changes;
			}
			if ( Array.isArray( info.errors ) ) {
				this.errors = info.errors;
			}
			if ( this.hasDiff ) {
				const wdiff = new WikEdDiff();
				wdiff.config.msg[ 'wiked-diff-empty' ] = this.msg( 'result-no-difference' );
				wdiff.config.msg.refillChange = ( number ) => this.msg( 'diff-review-change', number );
				wdiff.config.msg.refillError = ( number ) => this.msg( 'diff-review-error', number );
				this.diff = wdiff.diff( this.origWikicode, this.markedWikicode );
			}

			const wikipage = info.wikipage;
			if ( wikipage && wikipage.path && wikipage.domain && wikipage.protocol && wikipage.upage &&
				wikipage.editTime && wikipage.startTime ) {
				this.wikiAction = URI( wikipage.path )
					.domain( wikipage.domain )
					.protocol( wikipage.protocol )
					.query( { title: wikipage.upage, action: 'submit' } )
					.toString();
				this.editTime = wikipage.editTime;
				this.startTime = wikipage.startTime;
			}

			const fill = info.transforms && info.transforms.FillRef;
			const fillCount = fill && fill.metadata ? fill.metadata.count || 0 : 0;
			this.summary = this.msg( 'summary', fillCount, 0, 'reFill 2' );
		},
		savePage() {
			if ( this.canSave ) {
				this.$refs.form.submit();
			}
		}
	},
	watch: {
		$route: 'fetchData'
	},
	created() {
		this.fetchData();
	},
	mounted() {
		this.changeClickHandler = ( id ) => this.$refs.changeDialog && this.$refs.changeDialog.review( id );
		this.errorClickHandler = ( id ) => this.$refs.errorDialog && this.$refs.errorDialog.review( id );
		window.refillChangeClickHandler = this.changeClickHandler;
		window.refillErrorClickHandler = this.errorClickHandler;
	},
	beforeUnmount() {
		this.stopStream();
		if ( window.refillChangeClickHandler === this.changeClickHandler ) {
			delete window.refillChangeClickHandler;
		}
		if ( window.refillErrorClickHandler === this.errorClickHandler ) {
			delete window.refillErrorClickHandler;
		}
	}
};
</script>

<style lang="scss" scoped>
.icon-wrapper {
	position: relative;
	display: inline-block;
	padding: 0;
	width: 50px;
	height: 50px;
	line-height: 50px;
	vertical-align: top;

	.icon {
		position: absolute;
		font-size: 50px;
		line-height: 50px;
	}
	.successful {
		color: green;
	}
	.unsuccessful {
		color: red;
	}
}
.progress-wrapper {
	position: relative;
	display: inline-block;
	font-size: 20px;
	line-height: 50px;
	vertical-align: top;
}
.progress-description {
	font-size: 15px;
}
.fake-editform {
	display: none;
}
.action-card {
	padding-left: 8px;
	.tip {
		margin-right: 8px;
	}
	ul {
		padding-left: 24px;
		margin-top: 4px;
	}
}
</style>

<style lang="scss">
/* Materialize */
.wikEdDiffFragment {
	box-shadow: 0 1px 5px rgba(0,0,0,.2), 0 2px 2px rgba(0,0,0,.14), 0 3px 1px -2px rgba(0,0,0,.12) !important;
	border-radius: 2px !important;
	border: none !important;
}
</style>
