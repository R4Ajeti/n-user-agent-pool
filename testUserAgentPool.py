from n_user_agent.core.service.verbose_chrome_user_agent_pool_service import (
    VerboseChromeUserAgentPoolService,
)


def main() -> None:
    verboseChromeUserAgentPoolService = VerboseChromeUserAgentPoolService()
    verboseChromeUserAgentPoolService.run(
        releaseChannelList=["Stable"],
        count=10,
        platformFamilyList="Windows",
    )

    print("Final selected user-agent:", verboseChromeUserAgentPoolService.finalValueStr)
    print("Ranked user-agent list:", verboseChromeUserAgentPoolService.rankedUserAgentList)


if __name__ == "__main__":
    main()
