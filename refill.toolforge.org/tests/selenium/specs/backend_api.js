const backendUrls = [
	'http://localhost:5000'
];

const HTTP_STATUS_OK = 200;
const HTTP_STATUS_ACCEPTED = 202;
const HTTP_STATUS_METHOD_NOT_ALLOWED = 405;

async function requestApi( path, method = 'GET', payload ) {
	return browser.execute( async ( requestPath, requestMethod, requestPayload ) => {
		const options = {
			method: requestMethod,
			cache: 'no-store'
		};

		if ( requestPayload !== undefined ) {
			options.headers = { 'Content-Type': 'application/json' };
			options.body = JSON.stringify( requestPayload );
		}

		const response = await fetch( requestPath, options );
		const responseText = await response.text();
		const contentType = response.headers.get( 'content-type' ) || '';

		return {
			status: response.status,
			contentType,
			data: contentType.includes( 'application/json' ) ? JSON.parse( responseText ) : responseText
		};
	}, path, method, payload );
}

async function requestStatusStream( path ) {
	return browser.execute( async ( requestPath ) => {
		const response = await fetch( requestPath, { cache: 'no-store' } );
		const updates = await response.json();

		return {
			status: response.status,
			contentType: response.headers.get( 'content-type' ) || '',
			updates: updates.map( ( update ) => ( {
				state: update.state,
				flag: update.flag
			} ) )
		};
	}, path );
}

async function waitForTaskResult( task ) {
	let response;
	await browser.waitUntil( async () => {
		response = await requestApi(
			'/status/' + task.taskName + '/' + task.taskId
		);
		return response.status === HTTP_STATUS_OK &&
			[ 'SUCCESS', 'FAILURE', 'REVOKED' ].includes( response.data.state );
	}, {
		timeout: 120000,
		interval: 1000,
		timeoutMsg: 'expected the submitted job to reach a terminal state'
	} );

	return response;
}

function createBackendApiSuite( backendUrl ) {
	let submittedTask;

	describe( 'Backend API pages and jobs: ' + backendUrl, function () {
		this.timeout( 180000 );

		describe( 'Static pages', () => {
			it( 'loads the API index page', async () => {
				await browser.url( backendUrl + '/' );

				const swaggerUi = await $( '#swagger-ui' );
				await swaggerUi.waitForExist();
				const response = await requestApi( '/' );
				await expect( response.status ).toBe( HTTP_STATUS_OK );
			} );

			it( 'loads the Swagger JSON specification', async () => {
				await browser.url( backendUrl + '/swagger.json' );

				const response = await requestApi( '/swagger.json' );
				await expect( response.status ).toBe( HTTP_STATUS_OK );
				await expect( response.data.paths ).toHaveProperty( '/fixWikipage' );
			} );

			it( 'loads a Swagger UI CSS asset', async () => {
				await browser.url( backendUrl + '/swaggerui/swagger-ui.css' );

				const response = await requestApi( '/swaggerui/swagger-ui.css' );
				await expect( response.status ).toBe( HTTP_STATUS_OK );
				await expect( response.contentType ).toContain( 'text/css' );
			} );
		} );

		describe( 'API routes (python, flask, no celery)', function () {
			it( 'recognizes the POST-only /fixWikipage route', async () => {
				await browser.url( backendUrl + '/fixWikipage' );
				const response = await requestApi( '/fixWikipage' );
				await expect( response.status ).toBe( HTTP_STATUS_METHOD_NOT_ALLOWED );
			} );

			it( 'enqueues a page-fixing job from custom wikicode', async () => {
				await browser.url( backendUrl + '/' );

				const wikicode = [
					'Selenium backend API integration test.',
					'<ref name="selenium-example">[https://example.com/ Example Domain]</ref>',
					'<ref name="selenium-example-duplicate">[https://example.com/ Example Domain]</ref>',
					'<ref>{{cite journal|doi=10.1038/nature12373}}</ref>',
					'[https://example.com/]',
					'{{Reflist}}'
				].join( '\n' );
				const response = await requestApi( '/fixWikipage', 'POST', {
					page: 'Main Page',
					code: 'en',
					fam: 'wikipedia',
					wikicode,
					preferences: {
						dateFormat: { en: 'mdy' },
						addAccessDates: false
					}
				} );

				await expect( response.status ).toBe( HTTP_STATUS_ACCEPTED );
				await expect( response.data.taskName ).toBe( 'fixWikipage' );
				await expect( response.data.taskId ).toBeTruthy();
				submittedTask = response.data;
			} );

			it( 'streams updates for the submitted job', async () => {
				await browser.url( backendUrl + '/' );
				await browser.setTimeout( { script: 60000 } );

				const response = await requestStatusStream(
					'/statusStream/' + submittedTask.taskName + '/' + submittedTask.taskId
				);
				await expect( response.status ).toBe( HTTP_STATUS_OK );
				await expect( response.updates.length ).toBeGreaterThan( 0 );
				await expect( response.updates.some( ( update ) => update.state ) ).toBe( true );
				await expect( response.updates[ response.updates.length - 1 ].flag ).toBe( 'END' );
			} );
		} );

		describe( 'Celery-backed job processing', function () {
			it( 'returns the completed result for the submitted job', async () => {
				await browser.url( backendUrl + '/' );

				const response = await waitForTaskResult( submittedTask );

				await expect( response.status ).toBe( HTTP_STATUS_OK );
				await expect( response.data.state ).toBe( 'SUCCESS' );
				await expect( response.data.info.overall.totalTransforms ).toBe( 4 );
				await expect( response.data.info.changes.length ).toBeGreaterThan( 0 );
				await expect( response.data.info.wikicode ).toContain( 'Selenium backend API integration test.' );
				await expect( response.data.info.wikicode ).toContain( '{{Cite web|' );
				await expect( response.data.info.wikicode ).toContain( '<ref name="selenium-example"/>' );
				await expect( response.data.info.wikicode ).toContain( '[https://example.com/ Example Domain]' );
			} );

			it( 'fetches and processes a page when no wikicode is supplied', async () => {
				await browser.url( backendUrl + '/' );

				const submission = await requestApi( '/fixWikipage', 'POST', {
					page: 'Test',
					code: 'en',
					fam: 'wikipedia',
					preferences: {
						dateFormat: { en: 'mdy' },
						addAccessDates: false
					}
				} );

				await expect( submission.status ).toBe( HTTP_STATUS_ACCEPTED );
				await expect( submission.data.taskName ).toBe( 'fixWikipage' );
				const response = await waitForTaskResult( submission.data );

				await expect( response.status ).toBe( HTTP_STATUS_OK );
				await expect( response.data.state ).toBe( 'SUCCESS' );
				await expect( response.data.info.wikipage.page ).toBe( 'Test' );
				await expect( response.data.info.origWikicode.length ).toBeGreaterThan( 0 );
				await expect( response.data.info.wikicode.length ).toBeGreaterThan( 0 );
			} );

			it( 'converts complex wikicode and reports one citation error', async () => {
				await browser.url( backendUrl + '/' );

				const formatAccessDate = ( date ) => date.toLocaleDateString( 'en-US', {
					timeZone: 'UTC',
					year: 'numeric',
					month: 'long',
					day: 'numeric'
				} );
				const unavailableReference = '<ref>https://example.invalid/nope</ref>';
				const wikicode = [
					'Test 1.',
					'',
					unavailableReference,
					'',
					'<ref>https://www.politico.com/news/2026/12/05/nvidias-board-faces-new-threat-from-congress-01194786</ref>',
					'',
					'<ref>https://pubmed.ncbi.nlm.nih.gov/33400058/</ref>',
					'',
					'Test 2.',
					'',
					'== References ==',
					'{{Reflist}}'
				].join( '\n' );
				const expectedWithDates = [
					'Test 1.',
					'',
					unavailableReference,
					'',
					'<ref>{{Cite web|url=https://www.politico.com/news/2026/12/05/nvidias-board-faces-new-threat-from-congress-01194786|title=Nvidia’s board faces new threat from Congress|date=December 5, 2026|website=POLITICO|accessdate=ACCESS_DATE}}</ref>',
					'',
					'<ref>{{Cite journal|url=https://pubmed.ncbi.nlm.nih.gov/33400058/|title=Recent Developments on Therapeutic and Diagnostic Approaches for COVID-19|first1=Joydeb|last1=Majumder|first2=Tamara|last2=Minko|date=January 5, 2021|journal=The AAPS journal|volume=23|issue=1|pages=14|accessdate=ACCESS_DATE|via=PubMed|doi=10.1208/s12248-020-00532-2|pmid=33400058|pmc=7784226}}</ref>',
					'',
					'Test 2.',
					'',
					'== References ==',
					'{{Reflist}}'
				].join( '\n' );
				const accessDateAtStart = formatAccessDate( new Date() );
				const submission = await requestApi( '/fixWikipage', 'POST', {
					page: 'Test',
					code: 'en',
					fam: 'wikipedia',
					wikicode,
					preferences: {
						dateFormat: { en: 'mdy' },
						addAccessDates: true
					}
				} );

				await expect( submission.status ).toBe( HTTP_STATUS_ACCEPTED );
				const response = await waitForTaskResult( submission.data );
				const validAccessDates = [ accessDateAtStart, formatAccessDate( new Date() ) ];

				await expect( response.status ).toBe( HTTP_STATUS_OK );
				await expect( response.data.state ).toBe( 'SUCCESS' );
				const accessDates = [ ...response.data.info.wikicode.matchAll( /\|accessdate=([^|}]+)/g ) ];
				// Each live download can succeed independently. Keep the exact field
				// positions and check the complete output for the observed combination.
				const refs = response.data.info.wikicode.match( /<ref>\{\{Cite (?:web|journal)\|[^\n]*?<\/ref>/g ) || [];
				await expect( refs ).toHaveLength( 2 );
				const datedRefs = refs.filter( ( ref ) => ref.includes( '|accessdate=' ) );
				await expect( accessDates ).toHaveLength( datedRefs.length );
				let index = 0;
				const expectedWikicode = expectedWithDates.replace( /\|accessdate=ACCESS_DATE/g,
					( field ) => refs[ index++ ].includes( '|accessdate=' ) ? field : ''
				);
				for ( const accessDate of accessDates ) {
					await expect( validAccessDates ).toContain( accessDate[ 1 ] );
				}
				const normalizedWikicode = response.data.info.wikicode.replace(
					/\|accessdate=[^|}]+/g, '|accessdate=ACCESS_DATE'
				);
				await expect( normalizedWikicode ).toBe( expectedWikicode );
				await expect( response.data.info.changes.length ).toBe( 2 );
				await expect( response.data.info.errors.length ).toBe( 1 );
			} );
		} );
	} );
}

backendUrls.forEach( createBackendApiSuite );
