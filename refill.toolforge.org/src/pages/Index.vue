<template>
	<v-col
		id="main-content"
		lg="8"
		offset-lg="2"
		xl="6"
		offset-xl="3">
		<v-container fluid class="mcontainer">
			<v-row>
				<v-col cols="12">
					<h1 id="page-title">
						{{ msg( 'appname' ) }}
					</h1>
					<h2 class="tagline">
						{{ msg( 'tagline' ) }}
					</h2>
				</v-col>
			</v-row>

			<v-row>
				<v-col cols="12">
					<v-card>
						<v-card-text>
							<div class="wikipage-form">
								<v-text-field
									id="page-input"
									v-model="page"
									class="page"
									variant="underlined"
									placeholder=""
									:label="msg( 'fixwikipage-page' )"
									@keydown.enter="submitPageOnEnter"
								/>
								<v-text-field
									id="code-input"
									v-model="code"
									class="code"
									variant="underlined"
									:label="msg( 'fixwikipage-code' )"
									@update:model-value="saveWikiSetting( 'code', $event )"
								/>
								<v-text-field
									id="fam-input"
									v-model="fam"
									class="fam"
									variant="underlined"
									:label="msg( 'fixwikipage-fam' )"
									@update:model-value="saveWikiSetting( 'family', $event )"
								/>

								<v-btn
									id="submit-btn"
									:aria-label="msg( 'fixwikipage-submit' )"
									:loading="submitting"
									size="large"
									variant="outlined"
									color="primary"
									icon
									@click="fixWikipage">
									<v-icon>arrow_forward</v-icon>
								</v-btn>
							</div>
							<v-slide-y-transition>
								<div v-show="useCustomWikicode">
									<v-textarea
										id="wikicode-textarea"
										v-model="wikicode"
										:label="msg( 'fixwikicode-wikicode' )"
										@focus="onWikicodeFocus"
									/>
								</div>
							</v-slide-y-transition>
						</v-card-text>
					</v-card>
					<v-btn
						id="toggle-wikicode"
						variant="text"
						@click="useCustomWikicode = !useCustomWikicode">
						<v-icon start>
							{{ useCustomWikicode ? 'remove' : 'add' }}
						</v-icon>
						{{ msg( 'wikicode-toggle' ) }}
					</v-btn>
					<v-btn
						id="preferences-btn"
						variant="text"
						@click="$refs.preferences.show()">
						<v-icon start>
							settings
						</v-icon>
						{{ msg( 'preferences-button' ) }}
					</v-btn>
				</v-col>
			</v-row>
		</v-container>

		<v-snackbar
			v-model="showError"
		>
			<span>{{ error }}</span>
		</v-snackbar>
		<PreferencesEditor ref="preferences" @language-saved="setWikiCode" />
	</v-col>
</template>

<script>
import Utils from '../Utils';
import PreferencesEditor from '../components/PreferencesEditor';

export default {
	components: {
		PreferencesEditor
	},
	data() {
		return {
			fam: 'wikipedia',
			code: 'en',
			page: '',
			useCustomWikicode: false,
			wikicode: '<ref>http://example.com</ref>',
			submitting: false,
			error: '',
			showError: false
		};
	},
	methods: {
		setWikiCode( code ) {
			this.code = code;
			this.saveWikiSetting( 'code', code );
		},
		saveWikiSetting( setting, value ) {
			try {
				window.localStorage.setItem( 'refill-' + setting, value );
			} catch ( e ) {
				this.reportStorageError( e );
			}
		},
		reportStorageError( error ) {
			console.error( 'Could not access wiki settings in browser storage:', error );
			this.error = this.msg( 'wiki-settings-storage-error' );
			this.showError = true;
		},
		submitPageOnEnter( event ) {
			// Some browsers report the IME key code on the key that commits text.
			if ( !event.isComposing && event.keyCode !== 229 && !event.repeat ) {
				this.fixWikipage();
			}
		},
		fixWikipage() {
			this.submitTask( 'fixWikipage', {
				page: this.page,
				fam: this.fam,
				code: this.code,
				wikicode: this.useCustomWikicode ? this.wikicode : false
			} );
		},
		onWikicodeFocus() {
			if ( !this.page.length ) {
				this.page = this.msg( 'sandbox-page' );
			}
		},
		async submitTask( action, payload ) {
			if ( this.submitting ) {
				return;
			}
			this.submitting = true;
			this.showError = false;
			try {
				const response = await Utils.submitTask( action, payload );
				await this.$router.push( '/result/' + action + '/' + response.data.taskId );
			} catch ( e ) {
				const key = e && ( e.code === 'ECONNABORTED' || e.code === 'ETIMEDOUT' ) ?
					'submit-timeout' : 'submit-error';
				this.error = Utils.submissionError( e, this.msg( key ) );
				this.showError = true;
			} finally {
				this.submitting = false;
			}
		}
	},
	created() {
		this.api = this.$config.api;
		try {
			const code = window.localStorage.getItem( 'refill-code' );
			const family = window.localStorage.getItem( 'refill-family' );
			if ( code !== null ) {
				this.code = code;
			}
			if ( family !== null ) {
				this.fam = family;
			}
		} catch ( e ) {
			this.reportStorageError( e );
		}
	}
};
</script>

<style lang="scss" scoped>
.mcontainer {
  margin-top: -20%;
}
// Don't pull the content up under the fixed-height header when the window is small
@media (max-width: 959px), (max-height: 800px) {
  .mcontainer {
    margin-top: 0;
  }
}
.tagline {
  font-weight: normal;
}
.wikipage-form {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(3.5rem, 0.145fr) minmax(5.6rem, 0.26fr) auto;
  gap: 0.5rem;
}
@media (max-width: 599px) {
  .wikipage-form {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .page {
    grid-column: 1 / -1;
  }
  #submit-btn {
    grid-column: 1 / -1;
    justify-self: end;
  }
}
</style>
