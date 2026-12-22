const http = require( 'node:http' );

// opens the homepage, submits the given wikicode, and waits for the result page to load
async function submitWikicode( wikicode ) {
	await browser.url( '/?_=' + Date.now() );

	// open the custom wikicode textarea
	const toggle = await $( '#toggle-wikicode' );
	await toggle.waitForExist();
	await toggle.click();

	// wait for the textarea produced by v-textarea (Vuetify may render it asynchronously)
	const ta = await $( 'textarea' );
	await ta.waitForExist();
	// ensure it's focused and set the value
	await ta.click();
	await ta.setValue( wikicode );

	// submit
	const submit = await $( '#submit-btn' );
	await submit.waitForExist();
	await submit.click();

	// wait for navigation to result page
	await browser.waitUntil( async () => ( await browser.getUrl() ).includes( '/result/' ), { timeoutMsg: 'expected to navigate to result page' } );
}

describe( 'Results page with a citation that was expanded (green pencil icon)', function () {
	this.timeout( 180000 );

	beforeEach( async () => {
		const sample =
`Testing 123.<ref>https://example.com/</ref>

== References ==
{{Reflist}}
`;
		await submitWikicode( sample );
		const progress = await $( '.progress-wrapper' );
		await expect( progress ).toHaveText( expect.stringContaining( 'Success' ), { wait: 120000 } );
	} );
	it( 'no Webpack runtime errors', async () => {
		const runtimeError = await $( '#webpack-dev-server-client-overlay' );
		await expect( runtimeError ).not.toBeExisting();
	} );

	it( 'submits to the local backend', async () => {
		const requests = await browser.execute( () => performance.getEntriesByType( 'resource' ).map( ( entry ) => entry.name ) );
		await expect( requests ).toContain( 'http://localhost:5000/fixWikipage' );
	} );

	it( 'shows success message', async () => {
		const progress = await $( '.progress-wrapper' );
		await progress.waitForExist();
		await expect( progress ).toHaveText( expect.stringContaining( 'Success' ) );
	} );

	it( 'produces a diff with WikEdDiff', async () => {
		const diffInserts = await $$( '.wikEdDiffInsert' );
		await expect( diffInserts.length ).toBeGreaterThan( 0 );
	} );

	it( 'does not submit custom text against an unverified revision', async () => {
		await expect( $( '#preview-and-save-btn' ) ).toBeDisabled();
		await expect( $( '#result-wikicode' ) ).toHaveValue( expect.stringContaining( 'Testing 123.' ) );
		await expect( $( '.tip' ) ).toHaveText( expect.stringContaining( 'no verified source revision' ) );
		const taskInfo = await $( '#show-task-info-btn' );
		await taskInfo.waitForDisplayed();
		await browser.execute( ( element ) => element.focus(), taskInfo );
		await browser.keys( 'Enter' );
		await expect( taskInfo ).toHaveAttribute( 'aria-expanded', 'true' );
		const targetUrl = await $( '#target-url' );
		await targetUrl.waitForExist();
		await expect( targetUrl ).toHaveText( 'Target URL:' );
	} );

	it( 'pressing Enter on the pencil icon opens ChangeDetails.vue modal', async () => {
		const pencilIcon = await $( '.wikEdRefillChange' );
		await pencilIcon.waitForExist();
		await expect( pencilIcon ).toHaveAttribute( 'aria-label', 'Review citation change #0' );
		await expect( pencilIcon ).not.toHaveAttribute( 'title' );
		await browser.execute( ( element ) => element.focus(), pencilIcon );
		await expect( pencilIcon ).toBeFocused();
		await browser.keys( 'Enter' );

		const modal = await $( '#change-details' );
		await modal.waitForExist();
		await expect( modal ).toBeExisting();
	} );
} );

describe( 'Results page with a citation that couldn\'t be expanded (red pencil icon)', function () {
	this.timeout( 180000 );

	beforeEach( async () => {
		// .invalid is a reserved TLD that never resolves, so this fails deterministically
		await submitWikicode( '<ref>https://example.invalid/nope</ref>' );
	} );

	it( 'pressing Space on the red pencil icon opens ErrorDetails.vue modal', async () => {
		// the pencil only appears once the API has responded
		const pencilIcon = await $( '.wikEdRefillError' );
		await pencilIcon.waitForExist( { timeout: 120000 } );
		await expect( pencilIcon ).toHaveAttribute( 'aria-label', 'Review citation error #0' );
		await expect( pencilIcon ).not.toHaveAttribute( 'title' );
		await browser.execute( ( element ) => element.focus(), pencilIcon );
		await expect( pencilIcon ).toBeFocused();
		await browser.keys( 'Space' );

		const modal = await $( '#error-details' );
		await modal.waitForExist();
		await expect( modal ).toBeDisplayed();
	} );
} );

describe( 'Results page task failures', () => {
	it( 'explains a 404 from the initial status stream', async () => {
		await browser.url( '/result/fixWikipage/expired-id' );
		await expect( $( '.progress-description' ) ).toHaveText(
			'This task is no longer available. Submit the page again to start a new task.'
		);
	} );
	it( 'shows actionable redirect and unexpected error messages', async () => {
		const stream = await browser.mock( '**/statusStream/fixWikipage/*' );
		const cases = [
			{
				info: { error: { code: 'redirect', type: 'IsRedirectPageError' } },
				description: 'This page is a redirect. Enter the destination page instead.'
			},
			{
				info: { error: { code: 'missing-page', type: 'NoPageError' } },
				description: 'This page does not exist. Check the page name, language code, and wiki family.'
			},
			{
				info: { error: { code: 'unexpected', type: 'ValueError' } },
				description: 'The task failed with ValueError. Please report this problem and include task ID test-id.'
			},
			{
				info: { error: { code: 'task-unavailable' } },
				description: 'This task is no longer available. Submit the page again to start a new task.'
			},
			{
				info: {},
				description: 'The task failed without error details. Please report this problem and include task ID test-id.'
			}
		];

		try {
			for ( const testCase of cases ) {
				stream.respond(
					[ { state: 'FAILURE', info: testCase.info }, { flag: 'END' } ],
					{
						fetchResponse: false,
						statusCode: 200,
						headers: { 'content-type': 'application/json', 'access-control-allow-origin': '*' }
					}
				);
				await browser.url( '/result/fixWikipage/test-id' );
				await expect( $( '.progress-description' ) ).toHaveText( testCase.description );
			}
		} finally {
			await stream.restore();
		}
	} );
} );

describe( 'Results page streaming progress', () => {
	it( 'keeps the partial result visible while reconnecting and stops on success', async () => {
		const info = {
			overall: { currentTransform: 'FillRef', percentage: 0.5 },
			transforms: { FillRef: { percentage: 0.5, metadata: { count: 1 } } },
			changes: [],
			errors: [],
			origWikicode: 'Original text',
			wikicode: 'Updated text',
			markedWikicode: 'Updated text',
			wikipage: {
				path: '/w', domain: 'en.wikipedia.org', protocol: 'https',
				upage: 'Example', sourceRevision: 123, editTime: '20200101000000', startTime: '20200102000000'
			}
		};
		let firstResponse;
		let secondResponse;
		let requestCount = 0;
		const server = http.createServer( ( request, response ) => {
			response.writeHead( 200, {
				'Content-Type': 'application/json',
				'Access-Control-Allow-Origin': '*'
			} );
			requestCount++;
			if ( requestCount === 1 ) {
				firstResponse = response;
				response.write( '[' + JSON.stringify( { state: 'PROGRESS', info } ) + ',' );
			} else {
				secondResponse = response;
			}
		} );
		await new Promise( ( resolve ) => server.listen( 0, '127.0.0.1', resolve ) );
		const script = await browser.addInitScript( ( port ) => {
			const open = XMLHttpRequest.prototype.open;
			XMLHttpRequest.prototype.open = function ( method, url, ...args ) {
				const target = typeof url === 'string' && url.endsWith( '/statusStream/fixWikipage/stream-test-id' ) ?
					'http://127.0.0.1:' + port + '/stream' : url;
				return open.call( this, method, target, ...args );
			};
		}, server.address().port );

		try {
			await browser.url( '/result/fixWikipage/stream-test-id' );
			await expect( $( '.progress-wrapper' ) ).toHaveText( expect.stringContaining( 'not final' ) );
			await expect( $( '#result-wikicode' ) ).toHaveValue( 'Updated text' );

			firstResponse.end( '{"flag":"END"}]' );
			await browser.waitUntil( () => secondResponse !== undefined );
			await expect( $( '.progress-wrapper' ) ).toHaveText( expect.stringContaining( 'Processing' ) );
			await expect( $( '#result-wikicode' ) ).toHaveValue( 'Updated text' );

			secondResponse.end( JSON.stringify( [ { state: 'SUCCESS', info }, { flag: 'END' } ] ) );
			await expect( $( '.progress-wrapper' ) ).toHaveText( 'Success' );
			await expect( $( '#preview-and-save-btn' ) ).toBeEnabled();
			await expect( $( 'form.fake-editform' ) ).toHaveAttribute(
				'action', expect.stringContaining( 'https://en.wikipedia.org/w' )
			);
			await expect( $( 'input[name="editRevId"]' ) ).toHaveValue( '123' );
			await expect( $( 'input[name="wpEdittime"]' ) ).toHaveValue( info.wikipage.editTime );
			await expect( $( '#wpTextbox1' ) ).toHaveValue( info.wikicode );
			await expect( $( '.icon-wrapper .v-progress-circular' ) ).not.toBeExisting();
			await browser.pause( 500 );
			await expect( requestCount ).toBe( 2 );
		} finally {
			if ( firstResponse && !firstResponse.writableEnded ) {
				firstResponse.end();
			}
			if ( secondResponse && !secondResponse.writableEnded ) {
				secondResponse.end();
			}
			await script.remove();
			await new Promise( ( resolve ) => server.close( resolve ) );
		}
	} );
} );

describe( 'Results page source revision protection', () => {
	it( 'clears an earlier edit target when the final result has no verified revision', async () => {
		const wikipage = {
			path: '/w/index.php', domain: 'en.wikipedia.org', protocol: 'https',
			upage: 'Example', editTime: '20200101000000', startTime: '20200102000000'
		};
		const info = {
			origWikicode: 'Original text',
			wikicode: 'Updated text',
			markedWikicode: 'Updated text'
		};
		const stream = await browser.mock( '**/statusStream/fixWikipage/*' );
		try {
			for ( const finalPage of [ {}, wikipage ] ) {
				stream.respond( [
					{ state: 'PROGRESS', info: { ...info, wikipage: { ...wikipage, sourceRevision: 123 } } },
					{ state: 'SUCCESS', info: { ...info, wikipage: finalPage } },
					{ flag: 'END' }
				], {
					fetchResponse: false,
					statusCode: 200,
					headers: { 'content-type': 'application/json', 'access-control-allow-origin': '*' }
				} );
				await browser.url( '/result/fixWikipage/revision-test' );
				await expect( $( '.progress-wrapper' ) ).toHaveText( 'Success' );
				await expect( $( '#preview-and-save-btn' ) ).toBeDisabled();
				await expect( $( 'input[name="editRevId"]' ) ).toHaveValue( '' );
				await expect( $( 'input[name="wpEdittime"]' ) ).toHaveValue( '' );
			}
		} finally {
			await stream.restore();
		}
	} );
} );
